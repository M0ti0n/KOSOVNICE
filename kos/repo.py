"""Business data: materials, recognition groups, artikli (with kosovnica), naročila."""
import csv
from pathlib import Path
import json
import math
import re
import threading

from . import calc, recog
from .db import now


class AppError(ValueError):
    pass


class Conflict(AppError):
    pass


class NotFound(AppError):
    pass


def nkey(s):
    """Key for comparing names / drawing numbers: upper case, no spaces or dashes."""
    return re.sub(r"[\s\-_]+", "", str(s or "").upper())


_MTOK = re.compile(r"[A-ZČŠŽĆĐ]+|\d+(?:[.,]\d+)?")


def _mtoks(s):
    return [t.replace(",", ".") for t in _MTOK.findall(str(s or "").upper())]


def _contig(q, hay):
    n = len(q)
    return n == 0 or any(hay[i:i + n] == q for i in range(len(hay) - n + 1))


def material_matcher(query):
    """Filter MATERIAL in the search: whole words and whole numbers, not pieces of them.
    'PL 5' = 'PL5' → PL 5, PL 5 IN (not PL 25, not PL 10 in ST52); 'IDENT 00029' or '00029' → that IDENT;
    'INOX' / 'ST37' → the grade or group; 'PL 5 INOX' → name words then grade words.
    Returns test(name, ident, grade, group) -> bool, or None for an empty query."""
    q = str(query or "").strip()
    if not q:
        return None
    m = re.fullmatch(r"(?i)(?:ident\s*:?\s*)?(\d{3,6})", q)
    if m:
        want = m.group(1)
        return lambda name, ident, grade="", group="": bool(ident) and str(ident).strip().lstrip("0") == want.lstrip("0")
    qt = _mtoks(q)
    if not qt:
        return lambda *a: False

    def test(name, ident="", grade="", group=""):
        nt, gt, ct = _mtoks(name), _mtoks(grade), _mtoks(group)
        for k in range(len(qt), -1, -1):
            head, tail = qt[:k], qt[k:]
            if (not head or _contig(head, nt)) and (not tail or _contig(tail, gt) or _contig(tail, ct)):
                if head or tail:
                    return True
        return False
    return test


def clean_text(s, maxlen=400):
    return re.sub(r"\s+", " ", str(s or "")).strip()[:maxlen]


def clean_date(s, what="Rok dobave"):
    """'' or a real calendar date as YYYY-MM-DD (also accepts 31.12.2026 / 31. 12. 2026)."""
    import datetime
    s = str(s or "").strip()
    if not s:
        return ""
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s) or re.fullmatch(r"(\d{1,2})\.\s*(\d{1,2})\.\s*(\d{4})", s)
    try:
        if not m:
            raise ValueError
        y, mo, d = (m.group(1), m.group(2), m.group(3)) if len(m.group(1)) == 4 else (m.group(3), m.group(2), m.group(1))
        dt = datetime.date(int(y), int(mo), int(d))
        if not 2000 <= dt.year <= 2100:
            raise ValueError
        return dt.isoformat()
    except ValueError:
        raise AppError(f"{what} »{s}« ni veljaven datum.") from None


_UNIT_RX = re.compile(r"^\s*(?:x|×)?\s*(.*?)\s*(?:mm|kos\.?|kom\.?|pcs\.?|pc\.?|stk\.?|st\.?|stück|stuck|x|×)?\s*$", re.I)
_THOUSANDS_DOT = re.compile(r"^-?[1-9]\d{0,2}(?:\.\d{3})+$")
_THOUSANDS_SPACE = re.compile(r"^-?[1-9]\d{0,2}(?:[ \u00a0\u202f']\d{3})+(?:[.,]\d+)?$")


def snum(v):
    """A quantity or a size as people write it in drawings, lists and the BOM grid (Slovenian habits):
    '2 kos', '4x', '3 pcs', '1250 mm', '1.250,5', '1 250', '1.250' (= 1250: a dot followed by groups of exactly
    three digits is a thousands separator), '1,25' and '1.25'. None when it is not a usable number."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        f = float(v)
        return f if math.isfinite(f) else None
    t = str(v).strip()
    if not t:
        return None
    m = _UNIT_RX.match(t)
    t = (m.group(1) if m else t).strip()
    if _THOUSANDS_SPACE.match(t):
        t = re.sub(r"[ \u00a0\u202f']", "", t)
    if "." in t and "," in t:          # 1.250,5 (Slovenian) or 1,250.5 (English): the last one is the decimal mark
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif _THOUSANDS_DOT.match(t):
        t = t.replace(".", "")
    return fnum(t)


# the largest quantity, size (mm) or mass per unit a line takes: bigger is a typing error, and products of such
# numbers overflow to an infinite mass
MAX_VALUE = 10_000_000


def fnum(v):
    """A number from user input; None when empty or not a usable number (also inf / NaN, which would break
    the JSON sent to the browser and every sum)."""
    if v is None or v == "" or isinstance(v, bool):
        return None
    try:
        f = float(v) if isinstance(v, (int, float)) else float(str(v).strip().replace(" ", "").replace(",", "."))
    except (ValueError, OverflowError):
        return None
    return f if math.isfinite(f) else None


_UNIT_TAIL = re.compile(r"(mm|kos\.?|kom\.?|pcs\.?|x|×)$", re.I)
_THOUSANDS = re.compile(r"^-?[1-9]\d{0,2}(\.\d{3})+$")
_PLAIN = re.compile(r"^[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?$", re.I)


def tnum(v):
    """A number typed by a person, read the same way as the artikel grid reads it (core.js num()):
    '2 kos', '300 mm', '4x' -> 2, 300, 4; '1.250' -> 1250 (Slovene thousands); '1.250,5' / '1,250.5' -> 1250.5;
    '300,5' -> 300.5. None when empty; raises ValueError when there is text that is not a number."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else _bad(v)
    s = re.sub(r"[\s\u00a0\u202f']", "", str(v))
    if s == "":
        return None
    s = _UNIT_TAIL.sub("", re.sub(r"^[x×]", "", s, flags=re.I))
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif _THOUSANDS.match(s):
        s = s.replace(".", "")
    else:
        s = s.replace(",", ".", 1)
    if not _PLAIN.match(s):
        return _bad(v)
    try:
        f = float(s)
    except (ValueError, OverflowError):
        return _bad(v)
    return f if math.isfinite(f) else _bad(v)


def _bad(v):
    raise ValueError(str(v)[:40])


OFFER_TOKENS = ("{YYYY}", "{YY}", "{MM}", "{DD}", "{#}")


def clean_offer_format(v):
    """The offer number pattern: no spaces (GNEZDO matches a project by the first word of its name) and a {#}."""
    f = clean_text(v, 60).strip() or COMPANY_DEFAULT["offers"]["format"]
    if re.search(r"\s", f):
        raise AppError("Oblika številke ponudbe ne sme imeti presledkov (GNEZDO projekt prepozna po prvi besedi imena).")
    if "{#}" not in f:
        raise AppError("Oblika številke ponudbe mora imeti {#} – zaporedno številko.")
    if re.sub(r"\{(YYYY|YY|MM|DD|#)\}", "", f).count("{"):
        raise AppError("Oblika številke ponudbe: znani so le {YYYY}, {YY}, {MM}, {DD} in {#}.")
    return f


def n_postavk(n):
    """1 postavka, 2 postavki, 3 postavke, 5 postavk (101 postavka …)."""
    k = n % 100
    return f"{n} " + ("postavka" if k == 1 else "postavki" if k == 2 else "postavke" if k in (3, 4) else "postavk")


def okey(v):
    """An order or offer number as GNEZDO, SOVA and DETEL compare it: letters and numbers, leading zeros dropped
    (N26-0879 = N26-879 = n26 879)."""
    return "|".join(t.lstrip("0") or "0" if t.isdigit() else t for t in re.findall(r"[A-Z]+|\d+", str(v or "").upper()))


def is_offer(n):
    """An offer: it has an offer number and no order number yet."""
    return bool((n.get("offer_no") or "").strip()) and not (n.get("number") or "").strip()


def nar_label(n):
    """How a record is named on screen and on paper: its order number, or its offer number while it is an offer."""
    return (n.get("number") or "").strip() or (n.get("offer_no") or "").strip()


class Forbidden(AppError):
    pass


class Locked(AppError):
    """Soft lock: the screen must first be unlocked on purpose (small sum + confirm)."""
    pass


def _calc_type(ln):
    """A/B/C as given (any case); anything else -> guessed from the dimensions (old files sometimes have junk)."""
    c = str(ln.get("calc") or "").strip().upper()
    if c in ("A", "B", "C"):
        return c
    if not ln.get("calc"):
        return None
    return "B" if fnum(ln.get("width")) or fnum(ln.get("d_out")) else "A"


def require_unlock(unlocked):
    if not unlocked:
        raise Locked("To polje je zaklenjeno – najprej ga odkleni (🔒).")


PRINT_PLACEHOLDERS = {"company": "Podjetje d.o.o.", "address": "Ulica 1, 1000 Kraj",
                      "contact": "tel. +386 0 000 00 00 · info@podjetje.si"}

COMPANY_DEFAULT = {
    "print": {"company": "", "address": "", "contact": "", "logo": "", "orientation": "portrait",
              "font": 9, "colors": True, "note": "",
              "cols": {"mat": True, "ident": True, "dims": True, "corr": True, "mass": True},
              "footer": {"made": True, "checked": True, "sign": True}},
    "calc": {"weld_pct": 1.5, "weld_eur": 3.5, "kg_dec": 2, "scrap": {},
             "rounding": [{"category": "Okroglo polno", "kind": "bar", "length": 6},
                          {"category": "Lame", "kind": "bar", "length": 6},
                          {"category": "Pločevina", "kind": "sheet", "w": 2000, "h": 1000}]},
    # suggested sklopi for every order (a company profile adds its own): [{"name", "match": [patterns]}]
    "sklopi": [],
    # printing an order's drawings: where the order folders are, which drawings are printed
    "drawings": {"root": "", "inventor_only": True, "a4": True, "a3": True, "other": False, "copies": 1, "subs": True, "mirror": True,
                 "printers": {"A4": "", "A3": "", "A2": "", "A1": "", "A0": ""}},
    # PONUDBE: how a new offer number is suggested – {YYYY} {YY} {MM} {DD} the date, {#} the next free number that day
    "offers": {"format": "P-{YYYY}-{MM}-{DD}_{#}"},
    # Posebna pravila: special rules, each switched on/off with a check mark (Nastavitve → Posebna pravila)
    "rules": {
        # a piece over `over` % of the sheet counts the whole sheet as gross (woven mesh)
        "whole_sheet": {"on": True, "items": [{"category": "Vibro mreže", "w": 2000, "h": 1000, "over": 60}]},
        # material text on the drawing not recognised → line stays "preveri" instead of silently plain steel
        "grade_check": {"on": False},
        # laser-part DXF: closed contours inside the outline (windows, holes) are subtracted – this % of their area
        "dxf_holes": {"on": True, "pct": 100},
    },
    "stock": {"subtract_other": False},
    # file names for exports and PDFs: {naziv} {risba} {artikel} for an artikel, {stevilka} {naziv} {kupec} for an order
    "files": {"artikel": "{naziv} {risba}, {artikel}", "narocilo": "{stevilka} {naziv}",
              "keep_imports": False},  # keep the DWG/DXF/PDF/Excel a kosovnica was imported from (off: no extra copies)
}


def file_name(pattern, values):
    """'{naziv} {risba}, {artikel}' -> 'BOBEN POGONSKI 1567-52-12, 522674'. Empty parts drop out together with
    the comma/dash in front of them; characters Windows does not allow in file names become '-'."""
    out = re.sub(r"\{(\w+)\}", lambda m: "\x00" + str(values.get(m.group(1)) or "").strip() + "\x00", pattern or "")
    out = re.sub(r"[,;\-_ ]*\x00\x00", "", out)          # separator before an empty value
    out = out.replace("\x00", "")
    out = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]+', "-", out)
    out = re.sub(r"\s+", " ", out).strip(" ,;-_.")
    return out[:150] or "izvoz"


def _norm(v):
    """JSON text for comparing settings: 2000 and 2000.0 are the same number."""
    def f(x):
        if isinstance(x, bool) or x is None or isinstance(x, str):
            return x
        if isinstance(x, (int, float)):
            return float(x)
        if isinstance(x, dict):
            return {k: f(y) for k, y in x.items()}
        if isinstance(x, list):
            return [f(y) for y in x]
        return x
    return json.dumps(f(v), sort_keys=True)


def _merge(base, over):
    """Settings over the defaults; a section sent as something else than a section (files: null) keeps the
    stored one – it would break every export and printout."""
    out = dict(base)
    for k, v in (over if isinstance(over, dict) else {}).items():
        if isinstance(base.get(k), dict):
            if isinstance(v, dict):
                out[k] = _merge(base[k], v)
        else:
            out[k] = v
    return out


_COLOR_RX = re.compile(r"^#[0-9a-fA-F]{6}$")


def safe_color(v):
    """Colours end up in style attributes on every screen; accept only #rrggbb."""
    v = clean_text(v)
    if not v:
        return ""
    if not _COLOR_RX.match(v):
        raise AppError(f"Barva »{v}« ni veljavna. Uporabi obliko #rrggbb.")
    return v.lower()


class Repo:
    def __init__(self, db, seed_csv=None):
        self.db = db
        self._mats = None
        self._groups = None
        if seed_csv and not db.one("SELECT COUNT(*) AS n FROM materials")["n"]:
            self.import_seed(seed_csv)
        elif seed_csv:
            self._fill_alt(seed_csv)
        self.groups  # create default groups
        self.load_shapes()
        self.apply_rules(self.company())
        self._aidx, self._aidx_ver = None, None
        self._aidx_lock = threading.Lock()
        self._fill_dkeys()

    # ================================================================ settings / history
    def setting(self, k, default=None):
        r = self.db.one("SELECT v FROM settings WHERE k=?", (k,))
        return r["v"] if r else default

    def set_setting(self, k, v):
        if self.db.one("SELECT k FROM settings WHERE k=?", (k,)):
            self.db.exec("UPDATE settings SET v=? WHERE k=?", (str(v), k))
        else:
            self.db.exec("INSERT INTO settings (k, v) VALUES (?, ?)", (k, str(v)))

    # ---- company settings (shared) and the optional admin password
    def company(self, public=True):
        try:
            c = json.loads(self.setting("company") or "{}")
        except ValueError:
            c = {}
        old_ws = (c.get("calc") or {}).pop("whole_sheet", None) if isinstance(c.get("calc"), dict) else None
        if old_ws is not None and "rules" not in c:
            # settings saved by the first version kept the mesh rule under Izračun
            if isinstance(old_ws, list):
                c["rules"] = {"whole_sheet": {"on": True, "items": old_ws}}
            elif isinstance(old_ws, dict):
                c["rules"] = {"whole_sheet": {"on": bool(old_ws.get("on", True)), "items": old_ws.get("items") or []}}
        c = _merge(COMPANY_DEFAULT, c)
        pr = c.get("print") or {}
        for k, dummy in PRINT_PLACEHOLDERS.items():   # example data of earlier versions never goes on paper
            if str(pr.get(k) or "").strip() == dummy:
                pr[k] = ""
        c["has_password"] = bool(self.setting("admin_hash"))
        return c

    def check_admin(self, password, strict=False):
        """strict: the action is never open – a password must be set first (calculation settings, scrap for all)."""
        h = self.setting("admin_hash")
        if not h:
            if strict:
                raise AppError("Izračun je zaklenjen. Najprej nastavi geslo v Nastavitve → Sistem.")
            return True
        import hashlib
        if hashlib.sha256(("kosovnice:" + (password or "")).encode()).hexdigest() != h:
            raise Forbidden("Za to spremembo je potrebno geslo za skupne nastavitve.")
        return True

    def save_company(self, data, who, password="", unlocked=False):
        cur = self.company()
        cur.pop("has_password", None)
        for k in ("calc", "rules"):   # calculation settings and special rules change every kosovnica – deliberate unlock needed
            if k in data and not isinstance(data[k], dict):
                raise AppError("Neveljavne nastavitve.")
            if k in data and _norm(_merge(cur[k], data[k])) != _norm(cur[k]):
                require_unlock(unlocked)
        new = _merge(cur, {k: v for k, v in data.items() if k in COMPANY_DEFAULT})
        logo = new["print"].get("logo") or ""
        if logo and (not logo.startswith("data:image/") or len(logo) > 1_500_000):
            raise AppError("Logotip mora biti slika (PNG/JPG/SVG), največ ~1 MB.")
        from .stock import clean_settings   # (here: kos.stock imports this module)
        new["stock"] = clean_settings(new.get("stock"))
        from .imports import parse_sklopi
        new["sklopi"] = parse_sklopi(new.get("sklopi"))
        dr = new["drawings"] if isinstance(new.get("drawings"), dict) else dict(COMPANY_DEFAULT["drawings"])
        new["drawings"] = {"root": clean_text(dr.get("root"), 400),
                           **{k: bool(dr.get(k, COMPANY_DEFAULT["drawings"][k])) for k in ("inventor_only", "a4", "a3", "other", "subs", "mirror")},
                           "copies": max(1, min(10, int(fnum(dr.get("copies")) or 1))),
                           # paper format -> printer on the server (CUPS queue); "" = print from the browser
                           "printers": {p: (q if re.fullmatch(r"[A-Za-z0-9_.\-]{1,64}", q) else "")
                                        for p in ("A4", "A3", "A2", "A1", "A0")
                                        for q in [str(((dr.get("printers") or {}) if isinstance(dr.get("printers"), dict) else {}).get(p) or "").strip()]}}
        of = new.get("offers") if isinstance(new.get("offers"), dict) else {}
        new["offers"] = {"format": clean_offer_format(of.get("format"))}
        c = new["calc"]
        c["kg_dec"] = max(0, min(4, int(fnum(c.get("kg_dec")) or 0)))
        c["weld_pct"] = fnum(c.get("weld_pct")) or 0.0
        c["weld_eur"] = fnum(c.get("weld_eur")) or 0.0
        c["scrap"] = {k: fnum(v) for k, v in (c.get("scrap") or {}).items() if fnum(v) is not None}
        c["rounding"] = [r for r in (c.get("rounding") or []) if r.get("category")]
        c.pop("whole_sheet", None)
        ru = new["rules"]
        ws = ru.get("whole_sheet") if isinstance(ru.get("whole_sheet"), dict) else {}
        ru["whole_sheet"] = ws
        ws["on"] = bool(ws.get("on"))
        items = ws.get("items") if isinstance(ws.get("items"), list) else []
        ws["items"] = [{"category": clean_text(r.get("category")), "w": fnum(r.get("w")) or 0, "h": fnum(r.get("h")) or 0,
                        "over": max(0.0, min(100.0, fnum(r.get("over")) if fnum(r.get("over")) is not None else 60.0))}
                       for r in items if isinstance(r, dict) and clean_text(r.get("category"))]
        if any(r["w"] <= 0 or r["h"] <= 0 for r in ws["items"]):
            raise AppError("Pravilo cele table: vpiši širino in višino table.")
        gc = ru.get("grade_check")
        ru["grade_check"] = {"on": bool(gc.get("on")) if isinstance(gc, dict) else False}
        dh = ru.get("dxf_holes") if isinstance(ru.get("dxf_holes"), dict) else {}
        pct = fnum(dh.get("pct"))
        ru["dxf_holes"] = {"on": bool(dh.get("on", True)), "pct": max(0.0, min(100.0, pct if pct is not None else 100.0))}
        with self.db.transaction():
            self.set_setting("company", json.dumps(new, ensure_ascii=False))
            if "new_password" in data:
                import hashlib
                pw = str(data.get("new_password") or "")
                if pw:
                    self.set_setting("admin_hash", hashlib.sha256(("kosovnice:" + pw).encode()).hexdigest())
                else:
                    self.db.exec("DELETE FROM settings WHERE k=?", ("admin_hash",))
            self.log("company", 0, who, "posodobljene skupne nastavitve")
        out = self.company()
        self.apply_rules(out)
        return out

    @staticmethod
    def apply_rules(c):
        """Hand the switched-on special rules to the calculation and the import."""
        ru = c["rules"]
        calc.set_whole_sheet(ru["whole_sheet"]["items"] if ru["whole_sheet"].get("on") else [])
        recog.GRADE_CHECK = bool(ru["grade_check"].get("on"))

    def default_scrap(self, category, calc_t):
        sc = self.company()["calc"]["scrap"]
        if category in sc:  # set in Nastavitve → Izračun
            return sc[category]
        same = sorted(m["scrap"] or 0 for m in self.materials() if m["category"] == category)
        if same:  # what most materials of this category already have
            return same[len(same) // 2]
        return recog.guess_scrap(category, calc_t)

    def apply_scrap(self, category, scrap, who):
        mats = [m for m in self.materials(True) if m["category"] == category]
        with self.db.transaction():
            for m in mats:
                self.db.update("materials", m["id"], {"scrap": scrap, "updated": now(), "updated_by": who})
            self.log("company", 0, who, f"izmet {scrap * 100:.1f} % nastavljen za {len(mats)} materialov ({category})")
        self._mats_changed()
        return len(mats)

    def log(self, entity, eid, who, text):
        self.db.insert("history", {"entity": entity, "entity_id": eid, "at": now(), "who": who or "", "text": text})

    def history(self, entity, eid, limit=60):
        rows = self.db.q("SELECT at, who, text FROM history WHERE entity=? AND entity_id=? ORDER BY id DESC",
                         (entity, eid))
        return rows[:limit]

    # ================================================================ shapes (oblike)
    def shapes(self):
        raw = self.setting("shapes")
        try:
            rows = json.loads(raw) if raw else None
        except ValueError:
            rows = None
        if not rows:
            return recog.default_shapes()
        # a saved table keeps its edits, but gets the words added to the built-in shapes in later versions
        dflt = {r["name"]: r for r in recog.default_shapes()}
        for r in rows:
            d = dflt.get(r.get("name"))
            if d:
                have = {recog.norm_text(w) for w in r.get("words") or []}
                r["words"] = list(r.get("words") or []) + [w for w in d.get("words") or [] if recog.norm_text(w) not in have]
        return rows

    def load_shapes(self):
        recog.set_shapes(self.shapes())

    def save_shapes(self, rows, who):
        clean, seen = [], {}
        for r in rows:
            name = clean_text(r.get("name"))
            tpl = re.sub(r"\s+", " ", str(r.get("template") or "")).strip()
            words = list(dict.fromkeys(clean_text(w).upper() for w in r.get("words", []) if clean_text(w)))
            calc_t = str(r.get("calc") or "A").upper()
            if not name:
                raise AppError("Oblika mora imeti ime.")
            if not re.search(r"\{1(in)?\}", tpl):
                raise AppError(f"{name}: vzorec naziva mora vsebovati {{1}} (prva mera), npr. PL {{1}} ali _{{1}}x{{2}}.")
            if calc_t not in ("A", "B", "C"):
                raise AppError(f"{name}: izračun mora biti A, B ali C.")
            if not words:
                raise AppError(f"{name}: dodaj vsaj eno besedo, kot jo pišejo risbe.")
            row = {"name": name, "words": words, "template": tpl, "calc": calc_t, "sort": bool(r.get("sort"))}
            marks = list(dict.fromkeys(clean_text(w).upper() for w in r.get("marks", []) if clean_text(w)))
            if marks:
                row["marks"] = marks
            if r.get("family"):
                row["family"] = True
            add = clean_text(r.get("extra_add"), 20).upper()
            if add:
                row["extra_add"] = add
                row["extra_words"] = list(dict.fromkeys(clean_text(w).upper() for w in r.get("extra_words", []) if clean_text(w))) or [add]
                row["extra_off_words"] = list(dict.fromkeys(clean_text(w).upper() for w in r.get("extra_off_words", []) if clean_text(w)))
                if fnum(r.get("extra_over")):
                    row["extra_over"] = fnum(r.get("extra_over"))
            clean.append(row)
        if not clean:
            raise AppError("Tabela oblik je prazna.")
        with self.db.transaction():
            self.set_setting("shapes", json.dumps(clean, ensure_ascii=False))
            self.log("shapes", 0, who, "posodobljena tabela oblik")
        recog.set_shapes(clean)
        return clean

    def reset_shapes(self, who):
        with self.db.transaction():
            self.db.exec("DELETE FROM settings WHERE k=?", ("shapes",))
            self.log("shapes", 0, who, "tabela oblik ponastavljena na privzeto")
        self.load_shapes()

    # ================================================================ groups
    @property
    def groups(self):
        if self._groups is None:
            self._groups = recog.load_groups(self.db)
        return self._groups

    def groups_public(self):
        return [{k: g[k] for k in ("id", "sort", "name", "suffix", "color", "words", "rules", "notice",
                                   "density", "is_default")} for g in self.groups.rows]

    def save_groups(self, rows, who):
        """Replace the whole group table (the screen edits it as one list)."""
        if not any(int(r.get("is_default") or 0) for r in rows):
            raise AppError("Ena skupina mora biti privzeta (navadno jeklo).")
        with self.db.transaction():
            self.db.exec("DELETE FROM mat_groups")
            for i, r in enumerate(rows):
                name = clean_text(r.get("name"))
                if not name:
                    raise AppError("Skupina mora imeti ime.")
                self.db.insert("mat_groups", {
                    "sort": i * 10, "name": name, "suffix": clean_text(r.get("suffix")).upper(),
                    "color": safe_color(r.get("color")),
                    "words": json.dumps([clean_text(w) for w in r.get("words", []) if clean_text(w)], ensure_ascii=False),
                    "rules": json.dumps([clean_text(w) for w in r.get("rules", []) if clean_text(w)], ensure_ascii=False),
                    "notice": clean_text(r.get("notice")), "density": fnum(r.get("density")) or 7.85,
                    "is_default": 1 if int(r.get("is_default") or 0) else 0})
            self.log("groups", 0, who, "posodobljena tabela prepoznavanja")
        self._groups = None
        self._bump()

    def classify(self, base_name, material_text):
        g, hit, fallback = self.groups.classify(material_text)
        naziv = self.groups.compose(base_name, g)
        return {"group": g["name"] if g else "", "color": (g or {}).get("color") or "", "suffix": (g or {}).get("suffix") or "",
                "naziv": naziv, "fallback": fallback and bool(str(material_text or "").strip()),
                "notice": self.groups.notice_for(g, material_text)}

    # ================================================================ materials
    MAT_FIELDS = ["name", "ident", "unit_mass", "calc", "scrap", "category", "mat_short", "grade", "en", "din",
                  "wnr", "note", "active", "sap_pending", "alt"]

    def _fill_alt(self, path):
        """Databases made before 'alt' existed: copy the metric size of inch pipes from the seed once."""
        if self.setting("alt_filled") or not Path(path).exists():
            return
        with open(path, encoding="utf-8-sig", newline="") as f:
            rows = [r for r in csv.DictReader(f) if r.get("alt")]
        with self.db.transaction():
            for r in rows:
                m = self.db.one("SELECT id, name, alt FROM materials WHERE id=?", (int(r["id"]),))
                if m and nkey(m["name"]) == nkey(r["name"]) and not m["alt"]:
                    self.db.update("materials", m["id"], {"alt": clean_text(r["alt"])})
            self.set_setting("alt_filled", "1")
        self._mats = None

    def import_seed(self, path):
        with open(path, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        with self.db.transaction():
            for r in rows:
                self.db.insert("materials", {
                    "name": clean_text(r["name"]), "ident": clean_text(r.get("ident")),
                    "unit_mass": fnum(r["unit_mass"]), "calc": r["calc"], "scrap": fnum(r.get("scrap")) or 0,
                    "category": r.get("category", ""),
                    "mat_short": recog.short_from_old(r["name"], r.get("grade"), r.get("en"), r.get("din")),
                    "grade": r.get("grade", ""), "en": r.get("en", ""), "din": r.get("din", ""),
                    "wnr": r.get("wnr", ""), "note": r.get("note", ""), "active": int(r.get("active") or 1),
                    "sap_pending": 0, "updated": now(), "updated_by": "uvoz stare baze", "alt": clean_text(r.get("alt"))})

    def materials(self, include_inactive=False):
        if self._mats is None:
            self._mats = {m["id"]: m for m in self.db.q("SELECT * FROM materials")}
        ms = list(self._mats.values())
        return ms if include_inactive else [m for m in ms if m["active"]]

    def mat_dict(self):
        self.materials()
        return self._mats

    def material(self, mid):
        return self.mat_dict().get(int(mid))

    def _bump(self):
        self.mver = getattr(self, "mver", 0) + 1  # the server rebuilds its material matcher when this changes

    def _mats_changed(self):
        self._bump()
        self._mats = None

    def save_material(self, data, mid=None, who="", unlocked=False):
        row, old = self.material_row(data, mid, who, unlocked)
        with self.db.transaction():
            if old:
                self.db.update("materials", mid, row)
                changes = [f"{k}: {old[k]} → {row[k]}" for k in ("name", "ident", "unit_mass", "calc", "scrap", "active")
                           if str(old[k]) != str(row[k])]
                self.log("material", mid, who, "spremenjeno: " + ("; ".join(changes) or "opis"))
            else:
                mid = self.db.insert("materials", row)
                self.log("material", mid, who, "nov material")
        self._mats_changed()
        return mid

    def material_row(self, data, mid=None, who="", unlocked=False):
        """Check a material and build the row to store -> (row, old). Raises AppError/Locked; writes nothing."""
        name = re.sub(r"\s+", " ", str(data.get("name") or "")).strip().upper()
        if not name:
            raise AppError("Naziv je obvezen.")
        calc_t = str(data.get("calc") or "").upper()
        if calc_t not in ("A", "B", "C"):
            raise AppError("Izračun mora biti A, B ali C.")
        um = fnum(data.get("unit_mass"))
        if not um or um <= 0:
            raise AppError("Masa na enoto mora biti večja od 0.")
        ident = re.sub(r"\s+", "", str(data.get("ident") or ""))
        if ident and not ident.isdigit():
            raise AppError("IDENT sme vsebovati samo številke.")
        if ident and len(ident) < 5:
            ident = ident.zfill(5)
        old = self.material(mid) if mid else None
        if old and not unlocked:  # mass, scrap and calc type of an existing material change every kosovnica using it
            if (fnum(old["unit_mass"]) != um or str(old["calc"]) != calc_t
                    or (fnum(data.get("scrap")) is not None and abs((fnum(old["scrap"]) or 0) - fnum(data.get("scrap"))) > 1e-9)):
                require_unlock(False)
        # unique name (an existing duplicate may keep its name until it is cleaned up)
        if not old or nkey(old["name"]) != nkey(name):
            clash = [m for m in self.materials() if nkey(m["name"]) == nkey(name) and m["id"] != mid]
            if clash:
                raise AppError(f"Naziv {name} že obstaja (IDENT {clash[0]['ident'] or '—'}). "
                               f"Dodaj pripono, npr. {name} ST52.")
        if ident and (not old or old["ident"] != ident):
            clash = [m for m in self.materials(True) if m["ident"] == ident and m["id"] != mid]
            if clash:
                raise AppError(f"IDENT {ident} že uporablja {clash[0]['name']}.")
        sc = fnum(data.get("scrap"))
        if sc is None:  # not sent: keep what the material had (new: default for its category)
            sc = old["scrap"] if old else self.default_scrap(clean_text(data.get("category")), calc_t)
        if sc < 0 or sc > 5:
            raise AppError("Izmet mora biti med 0 in 500 %.")
        row = {
            "name": name, "ident": ident, "unit_mass": um, "calc": calc_t,
            "scrap": sc,
            "category": clean_text(data.get("category")), "mat_short": clean_text(data.get("mat_short"), 40).upper(),
            "grade": clean_text(data.get("grade")), "en": clean_text(data.get("en")), "din": clean_text(data.get("din")),
            "wnr": clean_text(data.get("wnr")), "note": clean_text(data.get("note"), 2000),
            "alt": clean_text(data.get("alt"), 80),
            "active": 0 if str(data.get("active", 1)) in ("0", "False", "false") else 1,
            "sap_pending": 1 if str(data.get("sap_pending", 0)) in ("1", "True", "true") else 0,
            "updated": now(), "updated_by": who,
        }
        return row, old

    def suggest_ident(self):
        nums = [int(m["ident"]) for m in self.materials(True) if (m["ident"] or "").isdigit()]
        floor = int(self.setting("ident_floor", "0") or 0)
        last = int(self.setting("ident_last_suggested", "0") or 0)
        nxt = max(nums + [floor, last]) + 1
        with self.db.transaction():
            self.set_setting("ident_last_suggested", nxt)
        return str(nxt).zfill(5)

    def material_usage(self, mid):
        return self.db.q("""SELECT DISTINCT a.id, a.drawing_no, a.drawing_name FROM art_lines l
                            JOIN artikli a ON a.id = l.artikel_id WHERE l.material_id=?""", (mid,))

    def new_material_proposal(self, naziv):
        name = re.sub(r"\s+", " ", str(naziv or "")).strip().upper()
        base, _, shape, rest, _ = recog.parse_shape_full(name)
        if base:  # 'jeklo okroglo 45 mangan' -> 'D 45 MN'
            grp, _, fallback = self.groups.classify(rest) if rest else (None, None, True)
            name = self.groups.compose(base, grp) if rest and not fallback else (base + " " + rest).strip().upper()
        g = self.groups.group_of_name(name)
        mass, calc_t, exact = recog.estimate_mass(name, (g or {}).get("density") or 7.85)
        cat = recog.guess_category(name)
        clash = [m for m in self.materials() if nkey(m["name"]) == nkey(name)]
        return {"name": name, "shape": shape or "", "unit_mass": mass, "calc": calc_t or "A", "exact": exact,
                "category": cat, "scrap": self.default_scrap(cat, calc_t or "A"),
                "group": (g or {}).get("name", ""), "color": (g or {}).get("color", ""),
                "mat_short": "" if not g or g.get("is_default") else (g["suffix"] or "").strip("-"),
                "exists": [{"id": m["id"], "ident": m["ident"]} for m in clash]}

    # ================================================================ problems (Opozorila)
    def problems(self):
        mats = self.materials()
        by = {}
        for m in mats:
            by.setdefault(nkey(m["name"]), []).append(m)
        used = {r["material_id"] for r in self.db.q("SELECT DISTINCT material_id FROM art_lines WHERE material_id IS NOT NULL")}
        out = []
        for k, grp in by.items():
            if len(grp) > 1:
                masses = {round(m["unit_mass"], 4) for m in grp}
                out.append({"type": "dup_name", "title": f"{grp[0]['name']} je v bazi {len(grp)}×",
                            "detail": " · ".join(f"{m['ident'] or '—'} {m['mat_short'] or m['grade'] or ''}".strip() for m in grp)
                            + (" · RAZLIČNE MASE" if len(masses) > 1 else ""),
                            "ids": [m["id"] for m in grp], "severity": 2 if len(masses) > 1 else 1})
        idents = {}
        for m in mats:
            if m["ident"]:
                idents.setdefault(m["ident"], []).append(m)
        for ident, grp in idents.items():
            if len(grp) > 1:
                out.append({"type": "dup_ident", "title": f"IDENT {ident} ima {len(grp)} materialov",
                            "detail": ", ".join(m["name"] for m in grp), "ids": [m["id"] for m in grp], "severity": 3})
        special = {"MN12": "MN", "MN7": "MN", "INOX": "IN", "HARDOX": "H", "OCR": "OCR"}
        for m in mats:
            g = self.groups.group_of_name(m["name"])
            want = special.get(m["mat_short"] or "")
            if want and (not g or g.get("is_default")):
                base = re.sub(r"[\s\-](MN\d*|IN|INOX|H|OCR)$", "", m["name"].upper())
                target = self.groups.compose(base, {"suffix": want})
                out.append({"type": "suffix", "title": f"{m['name']} je {m['mat_short']}, naziv nima pripone",
                            "detail": f"predlog: {target}", "ids": [m["id"]], "rename_to": target, "severity": 3})
        for m in mats:
            if not m["ident"] and m["id"] in used:
                out.append({"type": "no_ident_used", "title": f"{m['name']} je v kosovnicah, nima IDENT",
                            "detail": "ne more v SAOP", "ids": [m["id"]], "severity": 2})
            if m["sap_pending"]:
                out.append({"type": "sap_pending", "title": f"{m['name']} še ni v SAOP",
                            "detail": f"IDENT {m['ident'] or '—'} – ustvari v SAOP in odkljukaj", "ids": [m["id"]], "severity": 1})
            if m["note"]:
                out.append({"type": "note", "title": f"{m['name']}: {m['note']}", "detail": "opomba ob pretvorbi",
                            "ids": [m["id"]], "severity": 0})
        order = {"dup_ident": 0, "suffix": 1, "dup_name": 2, "no_ident_used": 3, "sap_pending": 4, "note": 5}
        out.sort(key=lambda p: (order[p["type"]], p["title"]))
        return out

    # ================================================================ artikli
    def artikel(self, aid, with_lines=True):
        a = self.db.one("SELECT * FROM artikli WHERE id=?", (aid,))
        if a and with_lines:
            a["lines"] = self.db.q("SELECT * FROM art_lines WHERE artikel_id=? ORDER BY sort", (aid,))
        return a

    def _fill_dkeys(self):
        """dkey = drawing number without spaces/dashes, upper case – indexed, so lookups stay fast with 50 000 artikli."""
        rows = self.db.q("SELECT id, drawing_no FROM artikli WHERE dkey IS NULL")
        if rows:
            with self.db.transaction():
                for r in rows:
                    self.db.update("artikli", r["id"], {"dkey": nkey(r["drawing_no"])})

    def artikel_by_drawing(self, drawing_no):
        k = nkey(drawing_no)
        if not k:
            return None
        r = self.db.one("SELECT id FROM artikli WHERE dkey=?", (k,))
        return self.artikel(r["id"], with_lines=False) if r else None

    def bump_data_version(self):
        """Called by tools that write to the database directly (bulk import): the server rebuilds its search."""
        with self.db.transaction():
            self.set_setting("data_version", now())

    def _art_index(self):
        """Search index kept in memory (id, text, updated) – built once, kept current by _aidx_put,
        rebuilt when another program changed the data (data_version)."""
        ver = self.setting("data_version", "")
        with self._aidx_lock:
            if self._aidx is None or ver != self._aidx_ver:
                idx = [(r["id"], nkey(f"{r['drawing_name']} {r['drawing_no']} {r['artikel_no']}"), r["updated"] or "")
                       for r in self.db.q("SELECT id, artikel_no, drawing_no, drawing_name, updated FROM artikli")]
                idx.sort(key=lambda t: t[2], reverse=True)
                self._aidx, self._aidx_ver = idx, ver
            return self._aidx

    def artikel_by_no(self, artikel_no):
        n = re.sub(r"\D", "", str(artikel_no or ""))
        if not n:
            return None
        return self.db.one("SELECT * FROM artikli WHERE artikel_no=?", (n,))

    def search_artikli(self, q="", limit=60):
        # every word must be found in name, drawing number or artikel number: 'boben 1567', '522674', 'pogonski 52-12'
        toks = [nkey(t) for t in str(q or "").split() if nkey(t)]
        ids = []
        for aid, hay, _ in self._art_index():  # newest first
            if all(t in hay for t in toks):
                ids.append(aid)
                if len(ids) >= limit:
                    break
        if not ids:
            return []
        marks = ",".join("?" * len(ids))
        rows = {r["id"]: r for r in self.db.q(f"SELECT * FROM artikli WHERE id IN ({marks})", ids)}
        cnt = {r["artikel_id"]: r for r in self.db.q(
            f"""SELECT artikel_id, COUNT(*) AS n_lines, SUM(CASE WHEN flag<>'' THEN 1 ELSE 0 END) AS n_flags
                FROM art_lines WHERE artikel_id IN ({marks}) GROUP BY artikel_id""", ids)}
        out = []
        for aid in ids:
            if aid in rows:
                r = rows[aid]
                c = cnt.get(aid) or {}
                r["n_lines"], r["n_flags"] = c.get("n_lines") or 0, c.get("n_flags") or 0
                out.append(r)
        return out

    def _artikli_rows(self, ids):
        """List rows (as search_artikli gives them) for these artikli, in this order."""
        ids = [i for i in dict.fromkeys(ids)]
        out = []
        for k in range(0, len(ids), 500):
            part = ids[k:k + 500]
            marks = ",".join("?" * len(part))
            rows = {r["id"]: r for r in self.db.q(f"SELECT * FROM artikli WHERE id IN ({marks})", part)}
            cnt = {r["artikel_id"]: r for r in self.db.q(
                f"""SELECT artikel_id, COUNT(*) AS n_lines, SUM(CASE WHEN flag<>'' THEN 1 ELSE 0 END) AS n_flags
                    FROM art_lines WHERE artikel_id IN ({marks}) GROUP BY artikel_id""", part)}
            for aid in part:
                if aid in rows:
                    r = rows[aid]
                    c = cnt.get(aid) or {}
                    r["n_lines"], r["n_flags"] = c.get("n_lines") or 0, c.get("n_flags") or 0
                    out.append(r)
        return out

    def material_search(self, q="", key=None, limit=40):
        """Search by material: which artikli use it (directly or inside a sub-assembly) and in which orders.
        Without key: the matching materials that are used, with counts. With key ("m:<id>" or "t:<name>" for a
        material that is not in the base): the artikli and orders for that one material."""
        toks = [nkey(t) for t in str(q or "").split() if nkey(t)]
        if not toks and not key:
            return {"materials": []}
        mats = self.mat_dict()
        lines = self.db.q("SELECT artikel_id, material_id, naziv, pos, qty FROM art_lines WHERE kind<>'sub'")
        uses = {}   # key -> {artikel_id: [pos, ...]}
        names = {}
        for ln in lines:
            m = mats.get(ln["material_id"]) if ln["material_id"] else None
            if m:
                k = f"m:{m['id']}"
                if k not in names:
                    names[k] = (m["name"], m.get("ident") or "", m.get("mat_short") or "", m.get("category") or "")
            elif (ln["naziv"] or "").strip():
                nm = ln["naziv"].strip().upper()
                k = f"t:{nm}"
                names.setdefault(k, (nm, "", "", "ni v bazi"))
            else:
                continue
            if key and k != key:
                continue
            uses.setdefault(k, {}).setdefault(ln["artikel_id"], []).append(ln["pos"] or "")
        # who contains whom (sub-assemblies), and which orders hold which artikli
        parents = {}
        for r in self.db.q("SELECT artikel_id, child_id FROM art_lines WHERE kind='sub' AND child_id IS NOT NULL"):
            parents.setdefault(r["child_id"], set()).add(r["artikel_id"])
        in_orders = {}
        for r in self.db.q("SELECT narocilo_id, artikel_id FROM nar_lines WHERE artikel_id IS NOT NULL"):
            in_orders.setdefault(r["artikel_id"], set()).add(r["narocilo_id"])

        def spread(direct):
            """all artikli that contain these ones (through sub-assemblies, any depth) -> {id: via child id}"""
            via, todo = {}, list(direct)
            while todo:
                c = todo.pop()
                for p in parents.get(c, ()):
                    if p not in direct and p not in via:
                        via[p] = c
                        todo.append(p)
            return via

        if key:
            direct = uses.get(key, {})
            via = spread(set(direct))
            arts = self._artikli_rows(list(direct) + list(via))
            byid = {a["id"]: a for a in self._artikli_rows(list(set(via.values())))}
            for a in arts:
                if a["id"] in direct:
                    a["poz"] = sorted({p for p in direct[a["id"]] if p}, key=lambda p: (len(p), p))
                else:
                    c = byid.get(via[a["id"]]) or {}
                    a["via"] = c.get("drawing_no", "")
            arts.sort(key=lambda a: (a["id"] not in direct, a.get("updated") or ""), reverse=False)
            arts = [a for a in arts if a["id"] in direct] + [a for a in arts if a["id"] not in direct]
            nids = set()
            for a in arts:
                nids |= in_orders.get(a["id"], set())
            nars = []
            if nids:
                nars = [r for r in self.search_narocila() if r["id"] in nids]
                # which of the order's artikli use the material
                for r in nars:
                    r["uses"] = sorted({a["drawing_no"] for a in arts if r["id"] in in_orders.get(a["id"], set())})
            nm = names.get(key, ("", "", "", ""))
            return {"material": {"key": key, "name": nm[0], "ident": nm[1], "mat_short": nm[2], "category": nm[3]},
                    "artikli": arts, "narocila": nars}

        res = []
        test = material_matcher(q)
        for k, used in uses.items():
            nm = names[k]
            if test and not test(nm[0], nm[1], nm[2], nm[3]):
                continue
            direct = set(used)
            alla = direct | set(spread(direct))
            nids = set()
            for a in alla:
                nids |= in_orders.get(a, set())
            res.append({"key": k, "name": nm[0], "ident": nm[1], "mat_short": nm[2], "category": nm[3],
                        "n_art": len(direct), "n_via": len(alla) - len(direct), "n_nar": len(nids)})
        # exact name first, then the most used
        qn = nkey(q)
        res.sort(key=lambda r: (nkey(r["name"]) != qn, not nkey(r["name"]).startswith(qn), -r["n_art"], r["name"]))
        return {"materials": res[:limit], "more": max(0, len(res) - limit)}

    def advanced_search(self, f, limit=500):
        """ARTIKLI IN NAROČILA: all filters together. Text filters on artikli (artikel no., drawing no., name,
        material) and on orders (number / name / customer) also link the two lists: an artikel filter shows the
        orders that hold those artikli, an order filter the artikli in those orders (with their sub-assemblies).
        Dates (before / on / after a day) and users filter each list by its own records."""
        toks = lambda v: [nkey(t) for t in str(v or "").split() if nkey(t)]
        t_no, t_dr, t_nm, t_nar, t_mat = (toks(f.get(k)) for k in ("artikel_no", "drawing", "name", "order", "material"))
        art_text, nar_text = bool(t_no or t_dr or t_nm or t_mat), bool(t_nar)

        arts = self.db.q("""SELECT a.id, a.artikel_no, a.drawing_no, a.drawing_name, a.created, a.updated, a.author,
                                   a.created_by, COUNT(l.id) AS n_lines,
                                   SUM(CASE WHEN l.flag<>'' THEN 1 ELSE 0 END) AS n_flags
                            FROM artikli a LEFT JOIN art_lines l ON l.artikel_id = a.id
                            GROUP BY a.id, a.artikel_no, a.drawing_no, a.drawing_name, a.created, a.updated,
                                     a.author, a.created_by""")
        nars = self.search_narocila()
        parents, children = {}, {}
        for r in self.db.q("SELECT artikel_id, child_id FROM art_lines WHERE kind='sub' AND child_id IS NOT NULL"):
            parents.setdefault(r["child_id"], set()).add(r["artikel_id"])
            children.setdefault(r["artikel_id"], set()).add(r["child_id"])
        in_orders, order_arts = {}, {}
        for r in self.db.q("SELECT narocilo_id, artikel_id FROM nar_lines WHERE artikel_id IS NOT NULL"):
            in_orders.setdefault(r["artikel_id"], set()).add(r["narocilo_id"])
            order_arts.setdefault(r["narocilo_id"], set()).add(r["artikel_id"])

        def closure(start, graph):
            seen, todo = set(start), list(start)
            while todo:
                for x in graph.get(todo.pop(), ()):
                    if x not in seen:
                        seen.add(x)
                        todo.append(x)
            return seen

        # ---- artikli by their own text
        A = {a["id"]: a for a in arts}
        ids = set(A)
        if t_no:
            ids = {i for i in ids if all(t in nkey(A[i]["artikel_no"]) for t in t_no)}
        if t_dr:
            ids = {i for i in ids if all(t in nkey(A[i]["drawing_no"]) for t in t_dr)}
        if t_nm:
            ids = {i for i in ids if all(t in nkey(A[i]["drawing_name"]) for t in t_nm)}
        mat_info = {}
        if t_mat:   # uses a matching material: directly (positions) or inside a sub-assembly
            mats = self.mat_dict()
            direct = {}
            test = material_matcher(f.get("material"))
            for ln in self.db.q("SELECT artikel_id, material_id, naziv, pos FROM art_lines WHERE kind<>'sub'"):
                m = mats.get(ln["material_id"]) if ln["material_id"] else None
                hit = test(m["name"], m.get("ident"), m.get("mat_short"), m.get("category")) if m \
                    else bool(ln["naziv"]) and test(ln["naziv"], "", "", "")
                if hit:
                    d = direct.setdefault(ln["artikel_id"], {"poz": set(), "mats": set()})
                    d["poz"].add(ln["pos"] or "")
                    d["mats"].add(m["name"] if m else (ln["naziv"] or "").upper())
            for aid, d in direct.items():
                mat_info[aid] = {"mat_poz": sorted((p for p in d["poz"] if p), key=lambda p: (len(p), p)),
                                 "mat_names": sorted(d["mats"])}
            todo = list(direct)
            while todo:   # artikli that contain those as sub-assemblies
                c = todo.pop()
                for p_ in parents.get(c, ()):
                    if p_ not in mat_info:
                        mat_info[p_] = {"mat_via": A[c]["drawing_no"] if c in A else "", "mat_names": mat_info[c]["mat_names"]}
                        todo.append(p_)
            ids &= set(mat_info)
        # ---- orders by their own text
        N = {n["id"]: n for n in nars}
        nids = set(N)
        if t_nar:
            nids = {i for i in nids if all(t in nkey(f"{N[i]['number']} {N[i].get('offer_no') or ''} {N[i]['name']} {N[i]['customer']}") for t in t_nar)}
        if f.get("nar_kind") in ("narocila", "ponudbe"):   # Domov: orders only / offers only
            nids = {i for i in nids if bool(N[i].get("offer")) == (f["nar_kind"] == "ponudbe")}
        # ---- link the two
        if nar_text:   # artikli in those orders, with everything inside them
            in_sel = closure({a for n in nids for a in order_arts.get(n, ())}, children)
            ids = ids & in_sel if art_text else in_sel
        if art_text:   # orders holding those artikli (also as part of a bigger artikel)
            holders = closure(ids, parents)
            hold = {n for a in holders for n in in_orders.get(a, ())}
            nids &= hold
            for n in nids:
                N[n]["hits"] = sorted({A[a]["drawing_no"] for a in holders & order_arts.get(n, set()) if a in A})

        # ---- dates and users, each list by its own records
        def keep(r):
            for fld, key in (("created", "created"), ("updated", "updated")):
                day, op = str(f.get(key + "_date") or "")[:10], f.get(key + "_op") or "on"
                if day:
                    d = str(r.get(fld) or "")[:10]
                    if not d or (op == "before" and not d < day) or (op == "after" and not d > day) or (op == "on" and d != day):
                        return False
            cb, ub = str(f.get("created_by") or "").strip().lower(), str(f.get("updated_by") or "").strip().lower()
            if cb and cb not in str(r.get("created_by") or r.get("author") or "").lower():
                return False
            if ub and ub not in str(r.get("author") or "").lower():
                return False
            return True

        out_a = [A[i] for i in ids if keep(A[i])]
        for a in out_a:
            a.update(mat_info.get(a["id"], {}))
            a["n_orders"] = len({n for x in closure({a["id"]}, parents) for n in in_orders.get(x, ())})
        out_a.sort(key=lambda a: a["updated"] or "", reverse=True)
        out_n = [N[i] for i in nids if keep(N[i])]
        out_n.sort(key=lambda n: n["updated"] or "", reverse=True)
        users = sorted({u for r in arts + nars for u in (r.get("author"), r.get("created_by")) if u}, key=str.lower)
        return {"artikli": out_a[:limit], "n_artikli": len(out_a), "narocila": out_n[:limit], "n_narocila": len(out_n),
                "users": users}

    def artikli_attention(self, limit=500):
        """For Opozorila: artikli with rows to check, and artikli used in orders that still have no kosovnica."""
        flagged = self.db.q("""SELECT a.id, a.drawing_no, a.drawing_name, a.artikel_no, COUNT(*) AS n_flags
                               FROM art_lines l JOIN artikli a ON a.id = l.artikel_id WHERE l.flag<>''
                               GROUP BY a.id, a.drawing_no, a.drawing_name, a.artikel_no""")
        rows = self.db.q("""SELECT a.id, a.drawing_no, a.drawing_name, a.artikel_no, a.created, o.number, o.offer_no
                            FROM nar_lines n JOIN artikli a ON a.id = n.artikel_id JOIN narocila o ON o.id = n.narocilo_id
                            WHERE NOT EXISTS (SELECT 1 FROM art_lines l WHERE l.artikel_id = a.id)""")
        # an artikel in a real order is "brez kosovnice"; one only in offers (PONUDBE – maybe never won) is listed apart,
        # with the offers it is in, so lost offers don't fill the warnings
        by = {}
        for r in rows:
            a = by.setdefault(r["id"], {k: r[k] for k in ("id", "drawing_no", "drawing_name", "artikel_no", "created")} | {"orders": set(), "offers": set()})
            if (r["number"] or "").strip():
                a["orders"].add(r["number"])
            elif (r["offer_no"] or "").strip():
                a["offers"].add(r["offer_no"])
        empty, in_offers = [], []
        for a in by.values():
            orders, offers = sorted(a.pop("orders")), sorted(a.pop("offers"))
            if orders:
                empty.append(dict(a, orders=orders))
            else:
                in_offers.append(dict(a, offers=offers))
        return {"flagged": flagged[:limit], "flagged_total": len(flagged), "empty": empty[:limit], "empty_total": len(empty),
                "in_offers": in_offers[:limit], "in_offers_total": len(in_offers)}

    def artikel_full(self, aid):
        a = self.artikel(aid)
        if not a:
            return None
        mats = self.mat_dict()
        for ln in a["lines"]:
            if ln["kind"] == "mat" and ln["material_id"] and ln["material_id"] in mats:
                m = mats[ln["material_id"]]
                g = self.groups.group_of_name(m["name"])
                ln["material"] = {k: m.get(k) for k in ("id", "name", "ident", "unit_mass", "calc", "scrap", "mat_short", "alt",
                                                    "category", "grade", "en")}
                ln["material"]["color"] = (g or {}).get("color") or ""
            elif ln["kind"] == "sub" and ln["child_id"]:
                ch = self.artikel(ln["child_id"], with_lines=False)
                if ch:
                    rep = self.report_artikel(ch["id"], 1)
                    ln["child"] = {"id": ch["id"], "drawing_no": ch["drawing_no"], "drawing_name": ch["drawing_name"],
                                   "artikel_no": ch["artikel_no"], "net": rep["net"], "gross": rep["gross"]}
        a["used_in_art"] = self.db.q("""SELECT DISTINCT p.id, p.drawing_no, p.drawing_name, l.qty FROM art_lines l
                                        JOIN artikli p ON p.id=l.artikel_id WHERE l.child_id=?""", (aid,))
        a["used_in_nar"] = self.db.q("""SELECT DISTINCT n.id, n.number, n.offer_no, n.name, n.customer, n.status, l.qty FROM nar_lines l
                                        JOIN narocila n ON n.id=l.narocilo_id WHERE l.artikel_id=?""", (aid,))
        for u in a["used_in_nar"]:
            u["offer"], u["label"] = is_offer(u), nar_label(u)
        a["attachments"] = self.db.q("SELECT id, filename, uploaded, who FROM attachments WHERE artikel_id=? ORDER BY id DESC", (aid,))
        a["history"] = self.history("artikel", aid)
        if a.get("parent_id"):
            p = self.artikel(a["parent_id"], with_lines=False)
            a["parent"] = {"id": p["id"], "drawing_no": p["drawing_no"]} if p else None
        return a

    def _check_artikel_header(self, head, aid):
        dn = clean_text(head.get("drawing_no"))
        if not dn:
            raise AppError("Številka risbe je obvezna.")
        other = self.artikel_by_drawing(dn)
        if other and other["id"] != aid:
            raise AppError(f"Artikel z risbo {dn} že obstaja.")
        an = re.sub(r"\s+", "", str(head.get("artikel_no") or ""))
        if an:
            if not re.fullmatch(r"\d{6}", an):
                raise AppError("Številka artikla iz SAOP ima 6 številk.")
            o = self.artikel_by_no(an)
            if o and o["id"] != aid:
                raise AppError(f"Artikel {an} je že dodeljen risbi {o['drawing_no']}.")
        return {"drawing_no": dn, "dkey": nkey(dn), "drawing_name": clean_text(head.get("drawing_name")), "artikel_no": an,
                "revision": clean_text(head.get("revision"), 20), "note": clean_text(head.get("note"), 2000)}

    def _clean_line(self, ln):
        kind = "sub" if ln.get("kind") == "sub" else "mat"

        def ref(k):
            v = ln.get(k)
            if not v:
                return None
            try:
                v = int(v)
            except (TypeError, ValueError, OverflowError):
                v = 0
            if not 0 < v < 2 ** 53:
                raise AppError(f"Poz. {ln.get('pos') or '?'}: neveljaven {k}.")
            return v

        def typed(k, label):
            # the same reading as the artikel grid, so a value sent by a program is not saved differently from the
            # same text typed on screen; text that is not a number is refused instead of quietly becoming 1 or empty
            try:
                return tnum(ln.get(k))
            except ValueError:
                raise AppError(f"Poz. {clean_text(ln.get('pos'), 20) or '?'}: {label} »{clean_text(ln.get(k), 40)}« ni število.")
        out = {"pos": clean_text(ln.get("pos"), 20), "kind": kind,
               "material_id": ref("material_id"), "child_id": ref("child_id"),
               "naziv": clean_text(ln.get("naziv"), 200).upper(), "mat_text": clean_text(ln.get("mat_text"), 60),
               "unit_mass": typed("unit_mass", "masa na enoto"), "calc": _calc_type(ln),
               "qty": 1.0 if typed("qty", "kos") is None else typed("qty", "kos"),
               "length": typed("length", "dolžina"), "width": typed("width", "širina"),
               "d_out": typed("d_out", "zunanji premer"), "d_in": typed("d_in", "notranji premer"),
               "corr": None, "corr_expr": clean_text(ln.get("corr_expr"), 200),
               "note": clean_text(ln.get("note"), 500), "flag": clean_text(ln.get("flag"), 20),
               "source": clean_text(ln.get("source"), 60)}
        if out["corr_expr"]:
            try:
                out["corr"] = calc.eval_formula(out["corr_expr"])
            except calc.FormulaError as e:
                raise AppError(f"Poz. {out['pos'] or '?'}: korekcija »{out['corr_expr']}« – {e}")
            if not out["corr_expr"].startswith("="):
                out["corr_expr"] = ""  # plain number, no need to keep text
        elif typed("corr", "korekcija") is not None:
            out["corr"] = typed("corr", "korekcija")
        # only the position number (e.g. P15 between DXF parts P14 and P20): marked so it shows up under Opozorila
        blank = kind == "mat" and not out["material_id"] and not out["naziv"] and bool(out["pos"])
        if blank:
            out["flag"] = "prazno"
        elif out["flag"] == "prazno":
            out["flag"] = ""
        p = out["pos"] or "?"
        for k, label in (("qty", "kos"), ("length", "dolžina"), ("width", "širina"), ("d_out", "zunanji premer"),
                         ("d_in", "notranji premer"), ("unit_mass", "masa na enoto")):
            if out[k] is not None and out[k] < 0:
                raise AppError(f"Poz. {p}: {label} ne more biti negativna ({out[k]:g}).")
            if out[k] is not None and out[k] > MAX_VALUE:
                raise AppError(f"Poz. {p}: {label} je prevelika ({out[k]:g}) – največ {MAX_VALUE:,.0f}.".replace(",", " "))
        if out["corr"] is not None and out["corr"] > MAX_VALUE:
            raise AppError(f"Poz. {p}: korekcija je prevelika ({out['corr']:g}) – največ {MAX_VALUE:,.0f}.".replace(",", " "))
        if out["corr"] is not None and out["corr"] < 0:
            raise AppError(f"Poz. {p}: korekcija je material, ki se odvzame – ne more biti negativna ({out['corr']:g}). "
                           "Vpiši jo brez minusa.")
        if out["d_out"] and out["d_in"] and out["d_in"] >= out["d_out"]:
            raise AppError(f"Poz. {p}: notranji premer ({out['d_in']:g}) mora biti manjši od zunanjega ({out['d_out']:g}).")
        if kind == "sub" and out["child_id"] and not self.artikel(out["child_id"], with_lines=False):
            raise AppError(f"Poz. {p}: podsestav (artikel {out['child_id']}) ne obstaja več.")
        if out["material_id"]:
            m = self.material(out["material_id"])
            if not m:
                raise AppError(f"Poz. {p}: material (id {out['material_id']}) ne obstaja več v bazi – izberi ga znova.")
            out["naziv"] = m["name"]
            out["unit_mass"], out["calc"] = None, None
        return out

    def empty_artikel_for(self, drawing_no):
        """An artikel with this drawing number that has no kosovnica yet (e.g. created by an order) – a new
        kosovnica with the same number is saved into it instead of being refused as a duplicate."""
        a = self.artikel_by_drawing(drawing_no)
        if not a:
            return None
        n = self.db.one("SELECT COUNT(*) AS n FROM art_lines WHERE artikel_id=?", (a["id"],))["n"]
        return a if not n else None

    def save_artikel(self, data, aid=None, who="", base_updated=None):
        adopted = False
        if not aid:
            ex = self.empty_artikel_for(data.get("drawing_no"))
            if ex:
                adopted = True
                aid, base_updated = ex["id"], None
                data = dict(data)
                data["drawing_no"] = ex["drawing_no"]          # "test 77" typed → keeps the order's "TEST-77"
                for k in ("artikel_no", "drawing_name"):     # what the order already knew stays unless typed anew
                    if not str(data.get(k) or "").strip():
                        data[k] = ex.get(k) or ""
                data["_log"] = data.get("_log") or "kosovnica vnesena v obstoječi prazen artikel"
        head = self._check_artikel_header(data, aid)
        if aid:
            # fields the screen does not send (note, revision) keep their stored value
            for k in ("note", "revision"):
                if k not in data:
                    head.pop(k, None)
            if adopted:
                for k in ("parent_id", "positions"):
                    if data.get(k):
                        head[k] = data[k] if k == "parent_id" else clean_text(data[k], 100)
        if not isinstance(data.get("lines") or [], list) or not all(isinstance(l, dict) for l in data.get("lines") or []):
            raise AppError("Vrstice kosovnice niso prave oblike.")
        lines = [self._clean_line(l) for l in (data.get("lines") or [])]
        # a row with only its position number is kept: a position still to be filled in
        lines = [l for l in lines if l["material_id"] or l["child_id"] or l["naziv"] or (l["kind"] == "mat" and l["pos"])]
        with self.db.transaction():
            # again, now that no other save can run in between (two people, or a double click, with one number)
            other = self.artikel_by_drawing(head["drawing_no"])
            if other and other["id"] != aid:
                raise Conflict(f"Artikel z risbo {head['drawing_no']} je medtem shranil nekdo drug. Odpri ga in preveri.")
            if aid:
                cur = self.db.one("SELECT updated, drawing_no, drawing_name, artikel_no FROM artikli WHERE id=?", (aid,))
                if not cur:
                    raise AppError("Artikel ne obstaja.")
                if base_updated and cur["updated"] != base_updated:
                    raise Conflict("Artikel je medtem shranil nekdo drug. Osveži stran.")
                if adopted and self.db.one("SELECT COUNT(*) AS n FROM art_lines WHERE artikel_id=?", (aid,))["n"]:
                    # someone filled this empty artikel a moment ago – don't overwrite their kosovnica
                    raise Conflict(f"Artikel {head['drawing_no']} je medtem dobil kosovnico. Odpri ga in preveri.")
                head.update(updated=now(), author=who)
                self.db.update("artikli", aid, head)
                self.db.exec("DELETE FROM art_lines WHERE artikel_id=?", (aid,))
                self._sync_order_lines(aid, cur, head, who)
            else:
                t = now()
                head.update(created=t, updated=t, author=who, created_by=who, parent_id=data.get("parent_id"),
                            positions=clean_text(data.get("positions"), 100))
                aid = self.db.insert("artikli", head)
            for i, l in enumerate(lines):
                if l["kind"] == "sub" and self._cycle(aid, l["child_id"]):
                    raise AppError("Artikel ne more vsebovati samega sebe.")
                l.update(artikel_id=aid, sort=i)
                self.db.insert("art_lines", l)
            self.log("artikel", aid, who, data.get("_log") or f"shranjeno · {len(lines)} vrstic")
        self._aidx_put(aid, head)
        return aid

    def _sync_order_lines(self, aid, old, new, who):
        """An artikel renamed (drawing number, name, artikel number) in its own screen: the lines of orders that
        are not confirmed yet show the new values too. A confirmed order keeps what it was confirmed with.
        The line's own name / artikel number change only where they were the artikel's old one (or empty)."""
        same = lambda a, b: str(a or "").strip() == str(b or "").strip()
        if all(same(old.get(k), new.get(k, old.get(k))) for k in ("drawing_no", "drawing_name", "artikel_no")):
            return
        rows = self.db.q("""SELECT l.id, l.narocilo_id, l.drawing_no, l.name, l.artikel_no FROM nar_lines l
                            JOIN narocila n ON n.id = l.narocilo_id
                            WHERE l.artikel_id=? AND (n.status IS NULL OR n.status<>'potrjeno')""", (aid,))
        logged = set()
        for r in rows:
            upd = {}
            dn = new.get("drawing_no", old.get("drawing_no"))
            if not same(r["drawing_no"], dn):
                upd["drawing_no"] = dn
            nm = new.get("drawing_name", old.get("drawing_name"))
            if not same(r["name"], nm) and (not str(r["name"] or "").strip() or same(r["name"], old.get("drawing_name"))):
                upd["name"] = nm
            no = new.get("artikel_no", old.get("artikel_no"))
            if not same(r["artikel_no"], no) and (not str(r["artikel_no"] or "").strip() or same(r["artikel_no"], old.get("artikel_no"))):
                upd["artikel_no"] = no
            if not upd:
                continue
            self.db.update("nar_lines", r["id"], upd)
            if r["narocilo_id"] not in logged and "drawing_no" in upd:
                logged.add(r["narocilo_id"])
                self.log("narocilo", r["narocilo_id"], who, f"risba {r['drawing_no']} preimenovana v {dn} (v artiklu)")

    def check_artikel(self, data, aid=None):
        """Everything save_artikel would refuse, without writing (an import that makes many artikli checks
        them all first, so a bad one does not leave the others half written)."""
        self._check_artikel_header(data, aid)
        for l in data.get("lines") or []:
            if not isinstance(l, dict):
                raise AppError("Vrstica kosovnice ni prave oblike.")
            self._clean_line(l)

    def _aidx_put(self, aid, head=None):
        """Keep the in-memory search index current without rebuilding it (saved artikel goes to the top)."""
        with self._aidx_lock:
            idx = self._aidx
            if idx is None:
                return
            idx = [t for t in idx if t[0] != aid]
            if head is not None:
                idx.insert(0, (aid, nkey(f"{head.get('drawing_name') or ''} {head['drawing_no']} {head.get('artikel_no') or ''}"),
                               head.get("updated") or now()))
            self._aidx = idx

    def _cycle(self, parent, child):
        if parent == child:
            return True
        stack, seen = [child], set()
        while stack:
            c = stack.pop()
            if c == parent:
                return True
            if c in seen:
                continue
            seen.add(c)
            stack += [r["child_id"] for r in self.db.q("SELECT child_id FROM art_lines WHERE artikel_id=? AND kind='sub'", (c,))]
        return False

    def delete_artikel(self, aid, who=""):
        a = self.artikel_full(aid)
        if not a:
            raise NotFound("Artikel ne obstaja.")
        if a["used_in_art"] or a["used_in_nar"]:
            raise AppError("Artikel je uporabljen v: " + ", ".join(
                [x["drawing_no"] for x in a["used_in_art"]] + [x["label"] for x in a["used_in_nar"]]))
        with self.db.transaction():
            self.db.exec("DELETE FROM art_lines WHERE artikel_id=?", (aid,))
            self.db.exec("DELETE FROM attachments WHERE artikel_id=?", (aid,))
            self.db.exec("DELETE FROM artikli WHERE id=?", (aid,))
            self.log("artikel", aid, who, f"izbrisan {a['drawing_no']}")
        self._aidx_put(aid, None)

    def delete_artikli(self, ids, who=""):
        """Several artikli at once (search screen). One used in another selected artikel goes after that one;
        one used elsewhere (another artikel, an order) stays, with the reason."""
        left, done = [], []
        for i in ids:
            if isinstance(i, bool) or not isinstance(i, int) or not 0 < i < 2 ** 53:
                raise AppError("Neveljaven seznam artiklov.")
            if i not in left:
                left.append(i)
        why = {}
        while left:
            nxt = []
            for aid in left:
                try:
                    a = self.artikel(aid, with_lines=False)
                    self.delete_artikel(aid, who)
                    done.append({"id": aid, "drawing_no": a["drawing_no"]})
                except NotFound:
                    why[aid] = ("", "ne obstaja več")
                except AppError as e:
                    a = self.artikel(aid, with_lines=False) or {}
                    why[aid] = (a.get("drawing_no", ""), str(e))
                    nxt.append(aid)
            if len(nxt) == len(left):
                break
            left = nxt
            for aid in nxt:
                why.pop(aid, None)
        return {"deleted": done, "refused": [{"id": i, "drawing_no": d, "reason": r} for i, (d, r) in why.items()]}

    def artikel_from_positions(self, aid, positions, who=""):
        a = self.artikel(aid)
        want = [str(p).strip() for p in positions if str(p).strip()]
        if not a or not want:
            raise AppError("Izberi vsaj eno pozicijo.")
        lines = [l for l in a["lines"] if str(l["pos"]).strip() in want]
        dn = f"{a['drawing_no']}-POZ-{'-'.join(want)}"
        data = {"drawing_no": dn, "drawing_name": a["drawing_name"], "parent_id": aid, "positions": ",".join(want),
                "lines": lines, "_log": f"ustvarjeno iz {a['drawing_no']}, poz. {', '.join(want)}"}
        return self.save_artikel(data, None, who)

    def copy_artikel(self, aid, drawing_no, who=""):
        a = self.artikel(aid)
        if not a:
            raise AppError("Artikel ne obstaja.")
        data = dict(a)
        data.update(drawing_no=drawing_no, artikel_no="", _log=f"kopija iz {a['drawing_no']}")
        return self.save_artikel(data, None, who)

    def add_attachment(self, aid, filename, mime, blob, who=""):
        with self.db.transaction():
            self.db.insert("attachments", {"artikel_id": aid, "filename": filename[:200], "mime": mime,
                                           "data": blob, "uploaded": now(), "who": who})

    def attachment(self, att_id):
        return self.db.one("SELECT * FROM attachments WHERE id=?", (att_id,))

    def report_artikel(self, aid, count=1.0):
        if not self.artikel(aid, with_lines=False):
            raise AppError("Artikel ne obstaja.")
        rep = calc.explode(self.artikel, self.mat_dict(), [(aid, count, None)], self.groups)
        a = self.artikel(aid, with_lines=False)
        rep["root"] = a
        rep["count"] = count
        return rep

    # ================================================================ naročila
    def search_narocila(self, q="", status="", kind=""):
        """kind: "narocila" only orders, "ponudbe" only offers (no order number yet), "" both."""
        rows = self.db.q("""SELECT n.id, n.number, n.offer_no, n.name, n.customer, n.customer_ref, n.due_date, n.status, n.updated, n.author, n.created, n.created_by,
                                   (SELECT COUNT(*) FROM nar_lines l WHERE l.narocilo_id=n.id) AS n_lines
                            FROM narocila n""")
        for r in rows:
            r["number"], r["offer_no"] = r["number"] or "", r["offer_no"] or ""
            r["offer"] = is_offer(r)
        toks = [nkey(t) for t in str(q or "").split() if nkey(t)]
        if toks:
            rows = [r for r in rows if all(t in nkey(f"{r['number']} {r['offer_no']} {r['name']} {r['customer']} {r['customer_ref'] or ''}") for t in toks)]
        if status:
            rows = [r for r in rows if r["status"] == status]
        if kind in ("narocila", "ponudbe"):
            rows = [r for r in rows if r["offer"] == (kind == "ponudbe")]
        rows.sort(key=lambda r: r["updated"] or "", reverse=True)
        return rows

    def narocilo(self, nid):
        n = self.db.one("SELECT * FROM narocila WHERE id=?", (nid,))
        if n:
            n["number"], n["offer_no"] = n.get("number") or "", n.get("offer_no") or ""
            n["offer"] = is_offer(n)
            n["lines"] = self.db.q("SELECT * FROM nar_lines WHERE narocilo_id=? ORDER BY sort", (nid,))
        return n

    def narocilo_by_no(self, no):
        """An order by its order number or its offer number (GNEZDO projects may be named after either). Also as GNEZDO
        writes them: N26-879 for N26-0879 (leading zeros), and a whole project name ("P-2027-01-02_1 ELEVATOR": its first word)."""
        words = str(no or "").split()
        if not words or not nkey(no):
            return None
        rows = self.db.q("SELECT id, number, offer_no FROM narocila")
        for want in dict.fromkeys([str(no), words[0]]):       # as written, then the first word only
            for key in (nkey, okey):
                k = key(want)
                if not k:
                    continue
                for fld in ("number", "offer_no"):
                    hit = [r for r in rows if r[fld] and key(r[fld]) == k]
                    if len(hit) == 1:                          # N26-1 that fits two orders is not guessed
                        return self.narocilo(hit[0]["id"])
        return None

    def next_offer_no(self, today=None):
        """The suggested number for a new offer, from the pattern in Nastavitve → Ponudbe."""
        from datetime import date
        d = today or date.today()
        f = self.company()["offers"]["format"]
        head = f.replace("{YYYY}", f"{d:%Y}").replace("{YY}", f"{d:%y}").replace("{MM}", f"{d:%m}").replace("{DD}", f"{d:%d}")
        pre, post = head.split("{#}", 1)
        used = {nkey(r["offer_no"]) for r in self.db.q("SELECT offer_no FROM narocila") if r["offer_no"]}
        used |= {nkey(r["number"]) for r in self.db.q("SELECT number FROM narocila") if r["number"]}
        k = 1
        while nkey(f"{pre}{k}{post}") in used:
            k += 1
        return f"{pre}{k}{post}"

    def _temp_drawing_no(self, offer_no, taken):
        """A drawing number for an offer line typed without one (phone or sketch offer): <offer>-01, -02, …
        It is renamed in the artikel when the real drawing comes; the order line follows."""
        k = 1
        while True:
            dn = f"{offer_no}-{k:02d}"
            if nkey(dn) not in taken and not self.artikel_by_drawing(dn):
                taken.add(nkey(dn))
                return dn
            k += 1

    def _art_state(self, aid):
        """ok / preveri / nov for an artikel (looks through sub-artikli)."""
        rep = self.report_artikel(aid, 1)
        return self._state_of(self.artikel(aid)["lines"], rep), rep

    @staticmethod
    def _state_of(lines, rep):
        if not lines:
            return "nov"
        flagged = any(t.get("flag") for t in rep["tree"] if t["type"] == "mat")
        empty_sub = any(x in i for i in rep["issues"] for x in (
            "kosovnica še ni vnesena", ": prazne pozicije ", "podsestav ne obstaja več", "vsebuje samega sebe",
            "negativna masa", " – manjka dolžina", " – manjka mera", " – ni količine", " – masa ni znana"))
        return "preveri" if flagged or empty_sub else "ok"

    def frozen_artikel(self, nid, aid=None, drawing_no="", artikel_no="", line_id=None):
        """An artikel as it is frozen in a confirmed order (its snapshot), or None: the order is not confirmed,
        doesn't exist, or the artikel is not in it. The artikel may be in several lines and a line may have been
        taken over anew (»Prevzemi novo«): then the newest frozen version counts. Also an artikel deleted since.
        Returns the artikel (with lines), the frozen data its tree uses, its report and state."""
        n = self.narocilo(nid) if isinstance(nid, int) and not isinstance(nid, bool) and 0 < nid < 2 ** 53 else None
        if not n or n.get("status") != "potrjeno" or not n.get("snapshot"):
            return None
        try:
            snap = json.loads(n["snapshot"])
        except ValueError:
            return None
        # every place a frozen copy lives: the snapshot taken at confirmation, then each line taken over anew
        views = [(None, snap)] + [(lid, self._line_snap(snap, lid)) for lid in (snap.get("line_over") or {})]
        if line_id is not None and any(str(l["id"]) == str(line_id) for l in n["lines"]):
            # one line asked for: exactly what that line uses (one artikel in two lines may be frozen twice, differently)
            lid = str(line_id)
            views = [(lid if lid in (snap.get("line_over") or {}) else None, self._line_snap(snap, lid))]

        def find(arts):
            if aid is not None:
                return arts.get(str(aid))
            for a in arts.values():
                if drawing_no and nkey(a.get("drawing_no")) == nkey(drawing_no):
                    return a
                if artikel_no and (a.get("artikel_no") or "") == str(artikel_no).strip():
                    return a
            return None
        best = None
        for lid, v in views:
            a = find(v.get("artikli") or {})
            # later views win a tie: a line taken over anew is newer than the confirmation
            if a and (best is None or (a.get("updated") or "") >= (best[0].get("updated") or "")):
                best = (a, v, lid)
        if not best:
            return None
        a, v, lid = best
        load, mats = self._load_frozen(v)
        rep = calc.explode(load, mats, [(a["id"], 1, None)], self.groups, snap.get("whole_sheet"))
        when = n.get("confirmed_at")
        if lid is not None:
            root = next((l["artikel_id"] for l in n["lines"] if str(l["id"]) == str(lid)), None)
            ats = [r.get("at") or "" for r in snap.get("refreshed") or [] if r.get("artikel_id") == root]
            when = max(ats) if ats else when
        return {"artikel": a, "arts": {int(k): x for k, x in (v.get("artikli") or {}).items()}, "mats": mats,
                "report": rep, "state": self._state_of(a.get("lines") or [], rep), "order": n, "frozen_at": when}

    def artikel_states(self, ids):
        """Current ok / preveri / nov and net mass of artikli (an order tab with unsaved changes asks for these
        when it is shown again, since its artikli may have been fixed in the meantime)."""
        out = {}
        for aid in {int(i) for i in ids or [] if str(i).isdigit()}:
            a = self.artikel(aid, with_lines=False)
            if a:
                st, rep = self._art_state(aid)
                out[str(aid)] = {"state": st, "net": rep["net"], "drawing_no": a["drawing_no"],
                                 "drawing_name": a["drawing_name"] or "", "artikel_no": a["artikel_no"] or ""}
        return out

    def narocilo_full(self, nid):
        n = self.narocilo(nid)
        if not n:
            return None
        snap = json.loads(n["snapshot"]) if n.get("snapshot") else None
        done = 0
        for ln in n["lines"]:
            if not ln["artikel_id"]:
                ln["state"] = "manjka"
                continue
            if snap:
                a = self._line_snap(snap, ln["id"])["artikli"].get(str(ln["artikel_id"]))
                ln["state"] = "potrjeno"
                ln["net"] = snap["per_line"].get(str(ln["id"]), {}).get("net")
                live = self.artikel(ln["artikel_id"], with_lines=False)
                changed = self._changed_since_snapshot(self._line_snap(snap, ln["id"]), ln["artikel_id"])
                if changed:
                    ln["changed_after"] = True
                    ln["changed_items"] = changed
                ln["artikel"] = {"id": ln["artikel_id"], "drawing_no": (a or live or {}).get("drawing_no"),
                                 "artikel_no": (live or a or {}).get("artikel_no")}
                done += 1
                continue
            st, rep = self._art_state(ln["artikel_id"])
            a = self.artikel(ln["artikel_id"], with_lines=False)
            ln["state"] = st
            ln["net"] = rep["net"]
            ln["artikel"] = {"id": a["id"], "drawing_no": a["drawing_no"], "drawing_name": a["drawing_name"],
                             "artikel_no": a["artikel_no"]}
            ln["drawing_no"] = a["drawing_no"]     # renamed in the artikel before 2.11.4 – the order shows the artikel's
            if st != "nov":
                done += 1
        n["done"] = done
        n["sklopi"] = self._sklopi_of(n)
        n["snapshot"] = None
        n["frozen"] = bool(snap)
        n["history"] = self.history("narocilo", nid)
        return n

    def _link_target(self, ln):
        """The existing artikel _link_line would link this line to (without creating one)."""
        if ln.get("artikel_id") and isinstance(ln["artikel_id"], int):
            a = self.artikel(int(ln["artikel_id"]), with_lines=False)
            if a:
                return a
        a = self.artikel_by_no(ln.get("artikel_no")) if ln.get("artikel_no") else None
        return a or (self.artikel_by_drawing(ln["drawing_no"]) if ln.get("drawing_no") else None)

    def _link_line(self, ln, create_missing, who):
        """Find the artikel for an order line: by SAOP number, then by drawing number."""
        if ln.get("artikel_id") and self.artikel(int(ln["artikel_id"]), with_lines=False):
            return int(ln["artikel_id"]), False
        a = self.artikel_by_no(ln.get("artikel_no")) if ln.get("artikel_no") else None
        if not a and ln.get("drawing_no"):
            a = self.artikel_by_drawing(ln["drawing_no"])
        if a:
            return a["id"], False
        if create_missing and ln.get("drawing_no"):
            aid = self.save_artikel({"drawing_no": ln["drawing_no"], "drawing_name": ln.get("name") or "",
                                     "artikel_no": ln.get("artikel_no") or "", "lines": [],
                                     "_log": "ustvarjen iz naročila (kosovnica še ni vnesena)"}, None, who)
            return aid, True
        return None, False

    @staticmethod
    def clean_sklopi(rows):
        """SKLOPI of an order: [{id, name, color}] – names unique, ids kept so lines stay assigned when renamed."""
        if rows is not None and not isinstance(rows, list):
            raise AppError("Neveljaven seznam sklopov.")
        rows = [r for r in (rows or []) if isinstance(r, dict)]
        sid_of = lambda r: re.sub(r"[^\w]", "", str(r.get("id") or ""))[:20]   # "-" is reserved for "brez sklopa"
        explicit = {sid_of(r) for r in rows if sid_of(r)}
        out, seen_id, seen_name, n = [], set(), set(), 0
        for r in rows:
            name = clean_text(r.get("name"), 80)
            if not name:
                continue
            if nkey(name) in seen_name:
                raise AppError(f"Sklop »{name}« je že na seznamu.")
            sid = sid_of(r)
            if not sid or sid in seen_id:          # new sklop: an id nobody else uses (lines point to ids)
                n += 1
                while f"s{n}" in explicit or f"s{n}" in seen_id:
                    n += 1
                sid = f"s{n}"
            seen_id.add(sid)
            seen_name.add(nkey(name))
            col = str(r.get("color") or "").strip()
            out.append({"id": sid, "name": name, "color": col if re.fullmatch(r"#[0-9a-fA-F]{6}", col) else ""})
        return out

    def save_sklopi(self, nid, sklopi, line_map, who=""):
        """Change only the SKLOPI and which line is in which – allowed on a confirmed order too, because a
        sklop is just a label for production; it does not change any kosovnica."""
        n = self.narocilo(nid)
        if not n:
            raise AppError("Naročilo ne obstaja.")
        sk = self.clean_sklopi(sklopi)
        ids = {s["id"] for s in sk}
        before = {l["id"]: l.get("sklop") or "" for l in n["lines"]}
        if line_map is not None and not isinstance(line_map, dict):
            raise AppError("Neveljavna dodelitev sklopov.")
        with self.db.transaction():
            self.db.update("narocila", nid, {"sklopi": json.dumps(sk, ensure_ascii=False), "updated": now()})
            for l in n["lines"]:
                v = str((line_map or {}).get(str(l["id"]), before[l["id"]]) or "")
                v = v if v in ids else ""
                if v != before[l["id"]]:
                    self.db.exec("UPDATE nar_lines SET sklop=? WHERE id=?", (v, l["id"]))
            self.log("narocilo", nid, who, "sklopi: " + (", ".join(s["name"] for s in sk) or "—"))
        return sk

    def save_narocilo(self, data, nid=None, who="", base_updated=None, create_missing=True, warnings=None):
        number = clean_text(data.get("number"), 60)
        offer_no = clean_text(data.get("offer_no"), 60)
        if not number and not offer_no:
            raise AppError("Vpiši številko naročila (ali številko ponudbe, če je to ponudba).")
        if re.search(r"\s", offer_no):
            raise AppError("Številka ponudbe ne sme imeti presledkov (GNEZDO projekt prepozna po prvi besedi imena).")
        def checks():
            for r in self.db.q("SELECT id, number, offer_no FROM narocila"):
                if r["id"] == nid:
                    continue
                if number and nkey(number) in (nkey(r["number"]), nkey(r["offer_no"])):
                    raise AppError(f"Naročilo {number} že obstaja." if nkey(number) == nkey(r["number"])
                                   else f"{number} je že številka ponudbe pri {nar_label(r)}.")
                if offer_no and nkey(offer_no) in (nkey(r["number"]), nkey(r["offer_no"])):
                    raise AppError(f"Ponudba {offer_no} že obstaja." if nkey(offer_no) == nkey(r["offer_no"])
                                   else f"{offer_no} je že številka naročila.")
            if number and offer_no and nkey(number) == nkey(offer_no):
                raise AppError("Številka naročila in številka ponudbe morata biti različni.")
            if nid:
                cur = self.db.one("SELECT updated, status, number, offer_no FROM narocila WHERE id=?", (nid,))
                if not cur:
                    raise AppError("Naročilo ne obstaja.")
                if cur["status"] == "potrjeno":
                    raise AppError("Naročilo je potrjeno. Za spremembe ga najprej odkleni.")
                if base_updated and cur["updated"] != base_updated:
                    raise Conflict("Naročilo je medtem shranil nekdo drug. Osveži stran.")
                if (cur["number"] or "") and not number:
                    raise AppError("Naročilo ima številko – nazaj v ponudbo ga ne moreš spremeniti.")
                return cur
        prev = checks()
        created = []
        lines = []
        sklopi = self.clean_sklopi(data.get("sklopi"))
        sk_ids = {x["id"] for x in sklopi}
        if not isinstance(data.get("lines") or [], list) or not all(isinstance(l, dict) for l in data.get("lines") or []):
            raise AppError("Postavke naročila niso prave oblike.")
        old_offer = ((prev or {}).get("offer_no") or "").strip()
        if old_offer and offer_no and nkey(old_offer) != nkey(offer_no) and isinstance(data.get("lines"), list):
            # the offer got another number: its temporary artikli (<offer>-01 …) follow, unless used somewhere else.
            # Before new temporary numbers are given, so a new line can't get the number a renamed one takes.
            pat = re.compile(re.escape(old_offer) + r"-(\d{2,3})$", re.I)
            for ln in data["lines"]:
                if not isinstance(ln, dict):
                    continue
                dn0 = clean_text(ln.get("drawing_no"), 120)
                m = pat.match(dn0)
                t = m and self.artikel_by_drawing(dn0)
                if not t:
                    continue
                to = f"{offer_no}-{m.group(1)}"
                others = self.db.q("SELECT DISTINCT narocilo_id FROM nar_lines WHERE artikel_id=? AND narocilo_id<>?", (t["id"], nid or 0))
                parents = self.db.q("SELECT 1 FROM art_lines WHERE child_id=?", (t["id"],))
                if others or parents or self.artikel_by_drawing(to):
                    continue
                with self.db.transaction():
                    self.db.update("artikli", t["id"], {"drawing_no": to, "dkey": nkey(to), "updated": now(), "author": who})
                    self.log("artikel", t["id"], who, f"začasna številka {dn0} → {to} (ponudba {old_offer} → {offer_no})")
                self._aidx_put(t["id"], self.artikel(t["id"], with_lines=False))
                ln["drawing_no"] = to
        # drawing numbers already on the lines are not given again as a temporary number
        taken = {nkey(clean_text(l.get("drawing_no"), 120)) for l in data.get("lines") or [] if isinstance(l, dict)} - {""}
        for ln in data.get("lines") or []:
            dn = clean_text(ln.get("drawing_no"), 120)
            an = re.sub(r"\D", "", str(ln.get("artikel_no") or ""))
            if not (dn or an or ln.get("artikel_id")):
                if offer_no and clean_text(ln.get("name"), 200):
                    dn = self._temp_drawing_no(offer_no, taken)   # offer line with only a name: a temporary drawing number
                else:
                    continue
            try:
                q = tnum(ln.get("qty"))
            except ValueError:
                raise AppError(f"Postavka {clean_text(ln.get('pos'), 20) or dn or an}: kos »{clean_text(ln.get('qty'), 40)}« ni število.")
            q = 1.0 if q is None else q
            if q <= 0:
                raise AppError(f"Postavka {clean_text(ln.get('pos'), 20) or dn or an}: kos mora biti večji od 0 ({q:g}).")
            aid0 = ln.get("artikel_id")
            if aid0 is not None and not (isinstance(aid0, int) and not isinstance(aid0, bool) and 0 < aid0 < 2 ** 53):
                raise AppError(f"Postavka {dn or an}: neveljaven artikel.")
            lines.append({"pos": clean_text(ln.get("pos"), 20), "drawing_no": dn, "name": clean_text(ln.get("name"), 200),
                          "artikel_no": an, "artikel_id": aid0,
                          "qty": q,
                          "note": clean_text(ln.get("note"), 500),
                          "sklop": str(ln.get("sklop") or "") if str(ln.get("sklop") or "") in sk_ids else ""})
        head = {"number": number, "offer_no": offer_no, "name": clean_text(data.get("name")), "customer": clean_text(data.get("customer")),
                "due_date": clean_date(data.get("due_date")), "customer_ref": clean_text(data.get("customer_ref"), 60),
                "note": clean_text(data.get("note"), 2000), "sklopi": json.dumps(sklopi, ensure_ascii=False)}
        # an artikel number typed in the order goes to the artikel when that has none yet (SAOP gives the number
        # when the order is opened there); first check that no other artikel has it, before anything is written
        give = {}
        for ln in lines:
            an = ln["artikel_no"]
            if not an:
                continue
            what = f"Postavka {ln['pos'] or ln['drawing_no'] or an}"
            o = self.artikel_by_no(an)
            if o and not ln.get("artikel_id") and ln["drawing_no"] and nkey(o["drawing_no"]) != nkey(ln["drawing_no"]):
                # both typed and they don't belong together: never switch the line to another drawing silently
                raise AppError(f"{what}: številka artikla {an} pripada risbi {o['drawing_no']}, ne {ln['drawing_no']}.")
            t = self._link_target(ln)
            key = t["id"] if t else "nova:" + nkey(ln["drawing_no"])
            dn = t["drawing_no"] if t else ln["drawing_no"]
            if an in give and give[an][0] != key:
                raise AppError(f"Številka artikla {an} je v naročilu vpisana pri dveh risbah: {give[an][1]} in {dn}.")
            give[an] = (key, dn)
            if t and not t["artikel_no"] and o and o["id"] != t["id"]:
                raise AppError(f"{what}: številka artikla {an} je že dodeljena risbi {o['drawing_no']}.")
        for ln in lines:  # link outside the order transaction (may create artikli)
            aid, new = self._link_line(ln, create_missing, who)
            ln["artikel_id"] = aid
            if new:
                created.append(ln["drawing_no"])
            if aid:
                a = self.artikel(aid, with_lines=False)
                if ln["artikel_no"] and not a["artikel_no"]:
                    with self.db.transaction():
                        t = now()
                        self.db.update("artikli", aid, {"artikel_no": ln["artikel_no"], "updated": t, "author": who})
                        self.log("artikel", aid, who, f"številka artikla {ln['artikel_no']} vpisana iz naročila {number or offer_no}")
                    a = self.artikel(aid, with_lines=False)
                    self._aidx_put(aid, a)
                elif ln["artikel_no"] and a["artikel_no"] != ln["artikel_no"] and warnings is not None:
                    warnings.append(f"{a['drawing_no']}: artikel že ima številko {a['artikel_no']} – vpisana {ln['artikel_no']} "
                                    "ni prevzeta (spremeniš jo v artiklu).")
                ln["drawing_no"] = a["drawing_no"]
                ln["name"] = ln["name"] or a["drawing_name"]
                ln["artikel_no"] = a["artikel_no"] or ln["artikel_no"]
        with self.db.transaction():
            checks()   # again, now that no other save can run in between (two people, or a double click)
            if nid:
                head.update(updated=now(), author=who)
                self.db.update("narocila", nid, head)
                self.db.exec("DELETE FROM nar_lines WHERE narocilo_id=?", (nid,))
            else:
                t = now()
                head.update(status="osnutek", created=t, updated=t, author=who, created_by=who)
                nid = self.db.insert("narocila", head)
            for i, ln in enumerate(lines):
                ln.update(narocilo_id=nid, sort=i)
                self.db.insert("nar_lines", ln)
            self.log("narocilo", nid, who, f"shranjeno · {n_postavk(len(lines))}"
                     + (f" · novi artikli: {', '.join(created)}" if created else ""))
            if offer_no and number and not (prev or {}).get("number"):
                self.log("narocilo", nid, who, f"ponudba {offer_no} potrjena → naročilo {number}")
            if prev and nkey(prev.get("offer_no") or "") != nkey(offer_no):
                self.log("narocilo", nid, who, f"številka ponudbe: {prev.get('offer_no') or '—'} → {offer_no or '—'}"
                         + (" (GNEZDO projekt s prejšnjo številko ni več povezan)" if number and prev.get("offer_no") else ""))
        return nid, created

    def _load_frozen(self, snap):
        arts = {int(k): v for k, v in snap["artikli"].items()}
        mats = {int(k): v for k, v in snap["mats"].items()}
        return (lambda aid: arts.get(int(aid))), mats

    @staticmethod
    def _line_snap(snap, line_id):
        """The frozen data one order line uses: the snapshot taken at confirmation, plus what was later
        re-taken for this line only ('Prevzemi novo') – other lines keep their own frozen kosovnice."""
        over = (snap.get("line_over") or {}).get(str(line_id))
        if not over:
            return snap
        return {"artikli": {**snap["artikli"], **over["artikli"]}, "mats": {**snap["mats"], **over["mats"]},
                "per_line": snap.get("per_line", {})}

    @staticmethod
    def _snap_subtree(snap, aid, seen=None):
        """Artikel ids frozen for this line: the artikel and all its sub-artikli (as they were frozen)."""
        seen = seen if seen is not None else []
        if aid in seen:
            return seen
        seen.append(aid)
        a = snap["artikli"].get(str(aid)) or {}
        for l in a.get("lines", []):
            if l.get("kind") == "sub" and l.get("child_id"):
                Repo._snap_subtree(snap, l["child_id"], seen)
        return seen

    def _changed_since_snapshot(self, snap, aid):
        """Drawing numbers in this line's tree whose kosovnica was saved after it was frozen."""
        out = []
        for sid in self._snap_subtree(snap, aid):
            frozen = snap["artikli"].get(str(sid)) or {}
            live = self.artikel(sid, with_lines=False)
            if live is None:
                out.append(f"{frozen.get('drawing_no', sid)} (izbrisan)")
            elif (live.get("updated") or "") != (frozen.get("updated") or ""):
                out.append(live["drawing_no"])
        return out

    def _grab_tree(self, aid, arts, mat_ids):
        if aid in arts:
            return
        a = self.artikel(aid)
        if a is None:
            return
        arts[aid] = a
        for l in a["lines"]:
            if l["material_id"]:
                mat_ids.add(l["material_id"])
            if l["kind"] == "sub" and l["child_id"]:
                self._grab_tree(l["child_id"], arts, mat_ids)

    def refresh_narocilo_line(self, nid, line_id, who=""):
        """Confirmed order: take the current kosovnica of one line's artikel (and its sub-artikli) into the
        frozen snapshot – e.g. after the drawing got a new revision. The rest of the order stays frozen."""
        n = self.narocilo(nid)
        if not n or not n.get("snapshot"):
            raise AppError("Naročilo ni potrjeno – spremembe artiklov se že upoštevajo same.")
        ln = next((l for l in n["lines"] if str(l["id"]) == str(line_id)), None)
        if not ln or not ln["artikel_id"]:
            raise AppError("Postavka ne obstaja.")
        snap = json.loads(n["snapshot"])
        before = snap["per_line"].get(str(ln["id"]), {}).get("net") or 0.0
        arts, mat_ids = {}, set()
        self._grab_tree(ln["artikel_id"], arts, mat_ids)
        snap.setdefault("line_over", {})[str(ln["id"])] = {
            "artikli": {str(k): v for k, v in arts.items()},
            "mats": {str(mid): self.material(mid) for mid in mat_ids if self.material(mid)}}
        load, mats = self._load_frozen(self._line_snap(snap, ln["id"]))
        rep = calc.explode(load, mats, [(ln["artikel_id"], 1, None)], self.groups, snap.get("whole_sheet"))
        snap["per_line"][str(ln["id"])] = {"net": rep["net"], "gross": rep["gross"]}
        after = rep["net"]
        snap.setdefault("refreshed", []).append({"at": now(), "who": who, "artikel_id": ln["artikel_id"]})
        with self.db.transaction():
            self.db.update("narocila", nid, {"snapshot": json.dumps(snap, ensure_ascii=False), "updated": now()})
            self.log("narocilo", nid, who, f"prevzeta nova kosovnica {ln['drawing_no']} "
                                           f"(neto na kos {before:.2f} → {after:.2f} kg)")
        return before, after

    def confirm_narocilo(self, nid, who=""):
        n = self.narocilo(nid)
        if not n:
            raise AppError("Naročilo ne obstaja.")
        if n["offer"]:
            raise AppError("To je ponudba – kosovnice zamrzneš, ko je naročilo (najprej »V naročilo« in številka naročila).")
        if n["status"] == "potrjeno":
            raise AppError("Naročilo je že potrjeno.")
        missing = [l["drawing_no"] for l in n["lines"] if not l["artikel_id"]]
        if missing:
            raise AppError("Postavke brez artikla: " + ", ".join(missing))
        arts, mat_ids = {}, set()

        def grab(aid):
            if aid in arts:
                return
            a = self.artikel(aid)
            arts[aid] = a
            for l in a["lines"]:
                if l["material_id"]:
                    mat_ids.add(l["material_id"])
                if l["kind"] == "sub" and l["child_id"]:
                    grab(l["child_id"])
        for l in n["lines"]:
            grab(l["artikel_id"])
        mats = {mid: self.material(mid) for mid in mat_ids if self.material(mid)}
        per_line = {}
        for l in n["lines"]:
            rep = calc.explode(lambda a: arts.get(a), mats, [(l["artikel_id"], 1, None)], self.groups)
            per_line[str(l["id"])] = {"net": rep["net"], "gross": rep["gross"]}
        snap = {"at": now(), "artikli": {str(k): v for k, v in arts.items()},
                "mats": {str(k): v for k, v in mats.items()}, "per_line": per_line,
                "whole_sheet": list(calc.WHOLE_SHEET)}   # special rules as they were: later changes don't alter the order
        with self.db.transaction():
            t = now()
            self.db.update("narocila", nid, {"status": "potrjeno", "confirmed_at": t, "confirmed_by": who,
                                             "snapshot": json.dumps(snap, ensure_ascii=False), "updated": t})
            self.log("narocilo", nid, who, "potrjeno – kosovnice zamrznjene")

    def unlock_narocilo(self, nid, who=""):
        with self.db.transaction():
            self.db.update("narocila", nid, {"status": "osnutek", "snapshot": None, "confirmed_at": None,
                                             "updated": now()})
            self.log("narocilo", nid, who, "odklenjeno – kosovnice spet žive")

    @staticmethod
    def _sklopi_of(n):
        try:
            return json.loads(n.get("sklopi") or "[]") or []
        except ValueError:
            return []

    def report_narocilo(self, nid, count=1.0, sklopi=None):
        """sklopi: ids of SKLOPI to include ("-" = lines without a sklop); None or empty = the whole order."""
        n = self.narocilo(nid)
        if not n:
            raise AppError("Naročilo ne obstaja.")
        all_sk = self._sklopi_of(n)
        sel = [s for s in (sklopi or []) if s]
        if sel:
            n["lines"] = [l for l in n["lines"] if (l.get("sklop") or "-") in sel]
        roots = [(l["artikel_id"], (l["qty"] or 0) * count, l["pos"] or str(i + 1))
                 for i, l in enumerate(n["lines"]) if l["artikel_id"]]
        if n.get("snapshot"):  # every line from its own frozen data
            snap = json.loads(n["snapshot"])
            reps = []
            for i, l in enumerate(n["lines"]):
                if l["artikel_id"]:
                    load, mats = self._load_frozen(self._line_snap(snap, l["id"]))
                    reps.append(calc.explode(load, mats, [(l["artikel_id"], (l["qty"] or 0) * count, l["pos"] or str(i + 1))],
                                             self.groups, snap.get("whole_sheet")))
            rep = calc.merge_reports(reps)
            if snap.get("whole_sheet") is not None:
                rep["ws_rules"] = snap["whole_sheet"]      # the Excel formulas use the same frozen rule
        else:
            rep = calc.explode(self.artikel, self.mat_dict(), roots, self.groups)
        rep["root"] = {k: n.get(k) for k in ("id", "number", "offer_no", "offer", "name", "customer", "customer_ref", "due_date", "status", "confirmed_at")}
        rep["root"]["label"] = nar_label(n)
        rep["count"] = count
        names = {s["id"]: s["name"] for s in all_sk}
        rep["sklopi"] = [names.get(s, "brez sklopa" if s == "-" else s) for s in sel]   # what this report covers
        missing = [l["drawing_no"] for l in n["lines"] if not l["artikel_id"]]
        if missing:
            rep["issues"].insert(0, "Postavke brez artikla: " + ", ".join(missing))
        return rep

    def temp_artikli(self, nid):
        """An offer's temporary artikli (<offer>-01 …, made for lines with only a name) that nothing else uses."""
        n = self.db.one("SELECT offer_no FROM narocila WHERE id=?", (nid,))
        if not n or not (n["offer_no"] or "").strip():
            return []
        pat = re.compile(re.escape(n["offer_no"].strip()) + r"-\d{2,3}$", re.I)
        out = []
        for r in self.db.q("SELECT DISTINCT a.id, a.drawing_no FROM nar_lines l JOIN artikli a ON a.id=l.artikel_id WHERE l.narocilo_id=?", (nid,)):
            if not pat.match(r["drawing_no"] or ""):
                continue
            if self.db.q("SELECT 1 FROM nar_lines WHERE artikel_id=? AND narocilo_id<>?", (r["id"], nid)) or \
               self.db.q("SELECT 1 FROM art_lines WHERE child_id=?", (r["id"],)):
                continue
            out.append(r)
        return out

    def delete_narocilo(self, nid, who="", drop_temp=False):
        temps = self.temp_artikli(nid) if drop_temp else []
        with self.db.transaction():
            cur = self.db.one("SELECT status FROM narocila WHERE id=?", (nid,))
            if not cur:
                raise NotFound("Naročilo ne obstaja.")
            if cur["status"] == "potrjeno":
                raise AppError("Naročilo je potrjeno – ne morem ga izbrisati. Najprej ga odkleni.")
            self.db.exec("DELETE FROM nar_lines WHERE narocilo_id=?", (nid,))
            self.db.exec("DELETE FROM narocila WHERE id=?", (nid,))
            self.log("narocilo", nid, who, "izbrisano" + (f" · z začasnimi artikli {', '.join(t['drawing_no'] for t in temps)}" if temps else ""))
        for t in temps:
            try:
                self.delete_artikel(t["id"], who)
            except AppError:
                pass        # used again in the meantime: it stays
