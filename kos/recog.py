"""Material recognition: groups (suffix + colour), naziv parsing, mass estimate.

A drawing usually says   NAZIV = "PL 10"   MATERIAL = "MN12"
our database calls it    "PL 10 MN"
The group table maps material words to the suffix that is appended to NAZIV.

Word rules (editable in MATERIALI > Prepoznavanje):
  plain word   exact match after normalising (upper case, no spaces / dashes)
  #            any single digit             e.g. 1.4###, AISI3##
  *            any text                     e.g. CUSN*, CC48#
"""
import json
import math
import functools
import re

# manganese steel: every way drawings write it is our MN (X120Mn12, 50Mn7, Mn 12, mangan …)
MANGAN_WORDS = ["MN", "MN12", "MN 12", "MANG", "MANGAN", "MANGANESE", "X120MN12", "1.3401", "50MN7", "1.0913",
                "MN7", "MN 7", "X120 MN12", "HADFIELD"]

DEFAULT_GROUPS = [
    # name, suffix, colour, words, rules, notice, density, is_default
    ("INOX (kislinoodporni)", "IN", "#1d5fd6",
     ["316", "316L", "316TI", "1.4401", "1.4404", "1.4571", "V4A", "A4", "321", "1.4541",
      "430", "1.4016", "2205", "1.4462", "310S", "1.4845", "UNS S31600", "UNS S31603"],
     [], "na risbi {w} – v bazi je IN = 304, preveri", 7.95, 0),
    ("INOX", "IN", "#1d5fd6",
     ["INOX", "INOKS", "STAINLESS", "ROSTFREI", "ROSSFREI", "NIRO", "V2A", "A2", "304", "304L",
      "AISI 304", "AISI 304L", "1.4301", "1.4307", "1.4306", "X5CrNi18-10", "X2CrNi18-9",
      "UNS S30400", "UNS S30403", "SUS304"],
     ["1.4###", "AISI3##*", "AISI4##*", "UNSS3####", "UNSS4####", "SUS3##*"], "", 7.9, 0),
    ("Hardox", "H", "#e07a00",
     ["H", "HARD", "HARDOX", "HARDOX 400", "HARDOX 450", "HARDOX 500"], ["HARDOX*"], "", 7.85, 0),
    ("Mangan", "MN", "#1f8a4c",
     MANGAN_WORDS, [], "", 7.95, 0),
    ("OCR", "OCR", "#c2187a", ["OCR"], [], "", 7.85, 0),
    ("Bron", "-BRON", "#8a5a2b",
     ["BRON", "BRONZE", "BRONCA", "RG5", "RG7"],
     ["CUSN*", "GCUSN*", "GZCUSN*", "GCCUSN*", "CUPB*", "CUSNPB*", "CC48#*", "CC49#*"], "", 8.9, 0),
    ("C45 (poboljšano)", "C45", "#7b4fd0", ["C45", "C45E", "CK45", "1.0503"], [], "", 7.85, 0),
    ("Posebni primeri", "", "#7b4fd0", ["CORTEN", "S690QL"], [],
     "redek material – preveri pred naročilom", 7.85, 0),
    ("Navadno jeklo", "", "", ["GENERIC", "MILD", "ST37", "ST 37-2", "ST37-2", "RST37-2", "S235",
                                "S235JR", "S235JRG2", "ST52", "ST52-3", "S355", "S355J2", "S355J2G3",
                                "A36", "1.0037", "1.0038", "1.0570"], ["vse ostalo"], "", 7.85, 1),
]


def wnorm(s):
    """Normalise a material word: upper case, no spaces, dashes, underscores."""
    return re.sub(r"[\s\-_]+", "", str(s or "").upper())


def rule_regex(rule):
    r = wnorm(rule)
    out = ""
    for ch in r:
        if ch == "#":
            out += r"\d"
        elif ch == "*":
            out += ".*"
        else:
            out += re.escape(ch)
    return re.compile("^" + out + "$")


class Groups:
    def __init__(self, rows):
        self.rows = sorted(rows, key=lambda g: (g["sort"], g["id"]))
        for g in self.rows:
            g["_words"] = {wnorm(w) for w in g["words"]}
            g["_words_nodot"] = {w.replace(".", "") for w in g["_words"]}
            g["_rules"] = [rule_regex(r) for r in g["rules"] if r and r.lower() != "vse ostalo"]
        self.default = next((g for g in self.rows if g.get("is_default")), None)

    def classify(self, material_text):
        """-> (group, hit, is_fallback)"""
        m = wnorm(material_text)
        if not m:
            return self.default, "", False
        for g in self.rows:
            if m in g["_words"] or m.replace(".", "") in g["_words_nodot"]:
                return g, material_text, False
            for rx in g["_rules"]:
                if rx.match(m):
                    return g, material_text, False
        return self.default, material_text, True

    def group_of_name(self, naziv):
        """Which group a database NAZIV belongs to, by its suffix."""
        n = re.sub(r"\s+", " ", str(naziv or "").upper()).strip()
        best = None
        for g in self.rows:
            s = (g["suffix"] or "").upper()
            if not s:
                continue
            if s.startswith("-"):
                hit = n.endswith(s) or n.endswith(" " + s[1:])
            else:
                hit = n.endswith(" " + s) or n.endswith("-" + s)
            if hit and (best is None or len(s) > len(best["suffix"])):
                best = g
        return best or self.default

    @staticmethod
    def compose(base, group):
        base = re.sub(r"\s+", " ", str(base or "").upper()).strip()
        s = (group or {}).get("suffix") or ""
        if not s or not base:
            return base
        if base.endswith(" " + s.lstrip("-")) or base.endswith(s):
            return base
        return base + s if s.startswith("-") else base + " " + s

    def notice_for(self, group, material_text):
        n = (group or {}).get("notice") or ""
        return n.replace("{w}", str(material_text or "").strip()) if n else ""


# special rule (Nastavitve → Posebna pravila): unrecognised material text → "preveri" instead of plain steel
GRADE_CHECK = False


def load_groups(db):
    rows = db.q("SELECT * FROM mat_groups")
    if not rows:
        for i, g in enumerate(DEFAULT_GROUPS):
            db.insert("mat_groups", {"sort": i * 10, "name": g[0], "suffix": g[1], "color": g[2],
                                     "words": json.dumps(g[3], ensure_ascii=False),
                                     "rules": json.dumps(g[4], ensure_ascii=False),
                                     "notice": g[5], "density": g[6], "is_default": g[7]})
        db.commit()
        rows = db.q("SELECT * FROM mat_groups")
    for r in rows:
        r["words"] = json.loads(r["words"] or "[]")
        r["rules"] = json.loads(r["rules"] or "[]")
        r["is_default"] = int(r["is_default"] or 0)
        r["sort"] = int(r["sort"] or 0)
        c = str(r.get("color") or "").strip()
        r["color"] = c if re.fullmatch(r"#[0-9a-fA-F]{6}", c) else ""   # only safe values reach the pages
    return Groups(rows)


# ---------------------------------------------------------------- shapes
def num(s):
    if s is None:
        return None
    try:
        return float(str(s).replace(",", "."))
    except ValueError:
        return None


def fmt_dim(x):
    x = float(x)
    if x.is_integer():
        return str(int(x))
    return ("%g" % x).replace(".", ",")


NUM = r"(\d+(?:[.,]\d+)?)"
X = r"\s*[xX×\*/]\s*"

# Shape recognition: how a drawing writes a shape -> our NAZIV.
# Editable in MATERIALI > Prepoznavanje > Oblike; stored in settings['shapes'] as JSON.
# Row fields:
#   name      - label
#   words     - how drawings write the shape (case/šumniki/dash insensitive)
#   template  - our naziv; {1} {2} {3} = numbers in order, {1in} = pipe size in inches (1/2", 1 1/4", DN25)
#               the character between placeholders is the separator expected on the drawing: x or /
#   calc      - A (kg/m) / B (kg/m²) / C (kg/kos)
#   sort      - true: the first two dimensions are written bigger first (_50x8, CEV P 80x40x4)
#   extra_add, extra_words - optional addition after the shape (D 40 SV, CEV D 60,3x4 B) when one of
#               extra_words is on the drawing (in the name or the material column)
DEFAULT_SHAPES = [
    # special sheets first: their 'marks' may stand anywhere ('Blech 3 gelocht', 'rebrasta pločevina 5');
    # 'family' = drawings rarely give the full designation, so the user always picks from that family
    {"name": "Pločevina rebrasta", "template": "PL REB {1}", "calc": "B", "family": True,
     "words": ["PL REB", "REB", "RIFFELBLECH", "RIFFEL", "CHECKER PLATE", "CHEQUER PLATE", "DIAMOND PLATE"],
     "marks": ["REBRASTA", "GERIFFELT", "CHECKERED", "CHEQUERED"]},
    {"name": "Pločevina solzasta", "template": "PL SOLZ {1}", "calc": "B", "family": True,
     "words": ["PL SOLZ", "SOLZ", "TRÄNENBLECH", "TEARDROP PLATE"],
     "marks": ["SOLZASTA", "SOLZASTO", "TRÄNEN", "TEARDROP"]},
    {"name": "Pločevina perforirana", "template": "PL PER {1}", "calc": "B", "family": True,
     "words": ["PL PER", "PER", "LOCHBLECH", "PERFORATED PLATE"],
     "marks": ["PERFORIRANA", "PERFORIRANO", "LUKNJIČASTA", "LUKNJIČASTO", "GELOCHT", "PERFORIERT", "PERFORATED"]},
    {"name": "Pločevina ekspandirana", "template": "PL EKSP {1}", "calc": "B", "family": True,
     "words": ["PL EKSP", "EKSP", "STRECKMETALL", "EXPANDED METAL"],
     "marks": ["EKSPANDIRANA", "EKSPANDIRANO", "STRECKMETALL", "EXPANDED"]},
    {"name": "Pločevina", "template": "PL {1}", "calc": "B",
     "words": ["PL", "BL", "BLECH", "PLATE", "PLOČEVINA", "PLOČ", "PLOŠČA", "SHEET", "T="]},
    {"name": "Lama (ploščato jeklo)", "template": "_{1}x{2}", "calc": "A", "sort": True,
     "words": ["_", "LAMA", "FL", "FLA", "FLACH", "FLACHSTAHL", "FLACHEISEN", "FLAT", "FLAT BAR", "PLOŠČATO",
               "PLOŠČATO JEKLO", "JEKLO PLOŠČATO", "TRAK"]},
    {"name": "Cev colska", "template": "CEV {1in}x{2}", "calc": "A",
     "words": ["CEV", "CEV D", "ROHR", "PIPE", "R", "GEWINDEROHR", "NAVOJNA CEV"],
     "extra_add": "B", "extra_words": ["B", "BREZŠIVNA", "BREZŠIVNE", "BREZŠIVNO", "BREZŠIV", "NAHTLOS", "SEAMLESS", "SML"]},
    {"name": "Cev pravokotna", "template": "CEV P {1}x{2}x{3}", "calc": "A", "sort": True,
     "words": ["CEV P", "CEV PRAVOKOTNA", "PRAVOKOTNA CEV", "RHS", "RECHTECKROHR", "VKR", "MSH R", "TUBE", "RECTANGULAR TUBE",
               "SQUARE TUBE", "HOLLOW SECTION", "BOX SECTION", "PROFILROHR", "CEV"]},
    {"name": "Cev kvadratna", "template": "CEV K {1}x{2}x{3}", "calc": "A",
     "words": ["CEV K", "CEV KVADRATNA", "KVADRATNA CEV", "SHS", "QUADRATROHR", "SQUARE TUBE", "SQUARE HOLLOW SECTION"]},
    {"name": "Cev okrogla", "template": "CEV D {1}x{2}", "calc": "A",
     "words": ["CEV D", "CEV", "CEV OKROGLA", "OKROGLA CEV", "CHS", "ROHR", "TUBE", "PIPE", "RR", "PRECIZNA CEV",
               "PRÄZISIONSSTAHLROHR"],
     "extra_add": "B", "extra_words": ["B", "BREZŠIVNA", "BREZŠIVNE", "BREZŠIVNO", "BREZŠIV", "NAHTLOS", "SEAMLESS", "SML",
                                       "EN 10216", "EN 10297", "EN 10305 1", "DIN 2448", "DIN 1629", "DIN 2391"],
     "extra_off_words": ["VARJENA", "VARJENO", "VARJENE", "GESCHWEISST", "WELDED", "ERW", "EN 10217",
                         "EN 10219", "EN 10305 2", "EN 10305 3", "DIN 2458", "DIN 2394"],
     "extra_over": 5},
    {"name": "Kotnik ostri robovi", "template": "L< {1}x{2}x{3}", "calc": "A", "sort": True,
     "words": ["L<", "L OSTRI", "OSTRI KOTNIK", "KOTNIK OSTRI ROBOVI", "KOTNIK OSTRI"]},
    {"name": "Kotnik", "template": "L {1}x{2}x{3}", "calc": "A", "sort": True,
     "words": ["L", "KOTNIK", "WINKEL", "WINKELSTAHL", "ANGLE", "L PROFIL", "PROFIL L", "PROFIL", "EQUAL ANGLE",
               "UNEQUAL ANGLE", "ANGLE BAR", "ANGLE IRON"]},
    {"name": "IPE", "template": "IPE {1}", "calc": "A", "words": ["IPE"]},
    {"name": "HEA (IPBl)", "template": "HEA {1}", "calc": "A", "words": ["HEA", "IPBL", "IPB L", "HE A"]},
    {"name": "HEB (IPB)", "template": "HEB {1}", "calc": "A", "words": ["HEB", "IPB", "HE B"]},
    {"name": "HEM (IPBv)", "template": "HEM {1}", "calc": "A", "words": ["HEM", "IPBV", "IPB V", "HE M"]},
    {"name": "INP (I)", "template": "I {1}", "calc": "A", "words": ["INP", "IPN", "I", "I PROFIL"]},
    {"name": "UNP (U)", "template": "U {1}", "calc": "A", "words": ["UNP", "UPN", "U", "U PROFIL", "CHANNEL", "U CHANNEL"]},
    {"name": "UPE", "template": "UPE {1}", "calc": "A", "words": ["UPE"]},
    {"name": "UPS", "template": "UPS {1}x{2}", "calc": "A", "sort": True, "words": ["UPS"]},
    {"name": "ILS", "template": "ILS {1}", "calc": "A", "words": ["ILS"]},
    {"name": "HLS", "template": "HLS {1}", "calc": "A", "words": ["HLS"]},
    {"name": "T profil (enakokraki)", "template": "T {1}x{2}x{3}", "calc": "A",
     "words": ["T", "T PROFIL", "T NOSILEC", "PROFIL T"]},
    {"name": "T profil", "template": "T {1}", "calc": "A", "words": ["T", "T PROFIL", "T NOSILEC", "PROFIL T"]},
    {"name": "Hladno oblikovan profil (HOP)", "template": "HOP {1}x{2}x{3}", "calc": "A", "sort": True,
     "words": ["HOP", "HLADNO OBLIKOVAN PROFIL", "HLADNO OBLIKOVANI PROFIL", "HLADNO OBLIKOVAN"]},
    # woven wire mesh (not a sheet): opening x opening x wire, bought per m²
    {"name": "Vibro mreža (pletena)", "template": "MRE {1}x{2}x{3}", "calc": "B",
     "words": ["MRE", "MREŽA", "VIBRO MREŽA", "VIBRACIJSKA MREŽA", "PLETENA MREŽA", "TKANA MREŽA", "ŽIČNA MREŽA",
               "VIBRO SITO", "SITO", "WIRE MESH", "WOVEN MESH", "MESH"]},
    {"name": "Vibro mreža (kvadratna okenca)", "template": "MRE {1}x{1}x{2}", "calc": "B",
     "words": ["MRE", "MREŽA", "VIBRO MREŽA", "VIBRACIJSKA MREŽA", "PLETENA MREŽA", "TKANA MREŽA", "ŽIČNA MREŽA",
               "VIBRO SITO", "SITO", "WIRE MESH", "WOVEN MESH", "MESH"]},
    {"name": "Betonsko rebrasto jeklo", "template": "JBR {1}", "calc": "A",
     "words": ["JBR", "REBRASTO JEKLO", "BETONSKO JEKLO", "BETONSKO REBRASTO", "ARMATURA", "ARMATURNO JEKLO",
               "REBAR", "B500", "B500B", "RA"]},
    {"name": "Moznik (pero)", "template": "MOZ {1}x{2}", "calc": "A", "sort": True,
     "words": ["MOZ", "MOZNIK", "PERO", "KEY", "DIN 6885", "MOZNIK DIN 6885"]},
    {"name": "Vijak", "template": "VIJAK M{1}x{2}", "calc": "C",
     "words": ["VIJAK", "VIJAKI", "IMBUS VIJAK", "ŠESTROBI VIJAK", "SCREW", "BOLT", "DIN 933", "DIN 931", "DIN 912",
               "ISO 4017", "ISO 4014", "ISO 4762", "DIN 7984", "DIN 7991", "ISO 10642"]},
    {"name": "Matica", "template": "MATICA M{1}", "calc": "C",
     "words": ["MATICA", "NUT", "DIN 934", "DIN 985", "DIN 439", "ISO 4032", "ISO 4035", "ISO 7040", "SAMOVAROVALNA MATICA"]},
    {"name": "Podložka vzmetna", "template": "PODLOZKA M{1} V", "calc": "C",
     "words": ["VZMETNA PODLOŽKA", "DIN 127", "SPRING WASHER", "GROWER"],
     "marks": ["VZMETNA", "DIN 127", "GROWER", "SPRING"]},
    {"name": "Podložka", "template": "PODLOZKA M{1}", "calc": "C",
     "words": ["PODLOŽKA", "WASHER", "DIN 125", "DIN 9021", "ISO 7089", "ISO 7090", "ISO 7093"]},
    {"name": "Navojna palica", "template": "NAVOJNA PALICA M{1}", "calc": "A",
     "words": ["NAVOJNA PALICA", "NAVOJNA ŠIPKA", "DIN 975", "DIN 976", "THREADED ROD"]},
    {"name": "Okroglo votlo (bron puša)", "template": "D {1}/{2}", "calc": "A",
     "words": ["D", "Ø", "RD", "RUND", "OKROGLO", "PUŠA", "HOHLSTAB", "BUCHSE"]},
    {"name": "Okroglo polno", "template": "D {1}", "calc": "A",
     "words": ["D", "Ø", "FI", "RD", "RUND", "RUNDSTAHL", "ROUND", "ROUND BAR", "OKROGLO", "OKR", "PALICA", "JEKLO OKROGLO",
               "JEKLO OKR", "OKROGLO JEKLO", "OKROGLA PALICA"],
     "extra_add": "SV", "extra_words": ["SV", "H9", "H8", "H11", "SVETLO VLEČENO", "SVETLO VLEČEN", "VLEČENO", "BRUŠENO",
                                        "BLANK", "BLANKSTAHL", "GEZOGEN", "BLANK GEZOGEN", "BRIGHT", "COLD DRAWN"]},
    {"name": "Kvadrat polni", "template": "K {1}", "calc": "A",
     "words": ["K", "VK", "VIERKANT", "SQUARE", "SQUARE BAR", "KVADRAT", "JEKLO KVADRATNO", "KVADRATNO JEKLO"]},
    {"name": "Šestrobo", "template": "6 ROB {1}", "calc": "A",
     "words": ["6 ROB", "6ROB", "ŠESTROB", "ŠESTROBO", "SK", "SW", "SECHSKANT", "HEX", "HEX BAR", "HEXAGON"]},
]

_DEACC = str.maketrans("ČŠŽĆĐÄÖÜ", "CSZCDAOU")


def deacc(s):
    return str(s or "").upper().translate(_DEACC)


def norm_text(text):
    t = deacc(text).replace("×", "X").replace("∅", "Ø").replace("″", '"').replace("''", '"')
    t = re.sub(r"Ø\s*", "Ø ", t)
    t = re.sub(r"(?<=[A-Z])-(?=[A-Z])|(?<=\d)-(?=[A-Z])|(?<=[A-Z])-(?=\d)", " ", t)  # L-PROFIL, IPB-L, 40-BRON
    return re.sub(r"\s+", " ", t).strip()


SEP = {"x": r"\s*[X*]\s*", "/": r"\s*/\s*"}
INCH = (r"(?:DN\s*(?P<dn{i}>\d+)|(?P<fr{i}>\d+\s+\d/\d+|\d/\d+)\s*(?:\"|ZOLL?|COL|INCH)?"
        r"|(?P<in{i}>\d+(?:[.,]\d+)?)\s*(?:\"|ZOLL?|COL|INCH))")
INCH_OD = {"1/8": 10.2, "1/4": 13.5, "3/8": 17.2, "1/2": 21.3, "3/4": 26.9, "1": 33.7, "1 1/4": 42.4,
           "1 1/2": 48.3, "2": 60.3, "2 1/2": 76.1, "3": 88.9, "3 1/2": 101.6, "4": 114.3, "5": 139.7, "6": 168.3}
OD_INCH = {v: k for k, v in INCH_OD.items()}
DN_INCH = {6: "1/8", 8: "1/4", 10: "3/8", 15: "1/2", 20: "3/4", 25: "1", 32: "1 1/4", 40: "1 1/2", 50: "2",
           65: "2 1/2", 80: "3", 90: "3 1/2", 100: "4", 125: "5", 150: "6"}


def _words_rx(words, digits_follow=False):
    """digits_follow: a number may follow the word directly (IPE180, D40, CEV D12x1) – for shape words."""
    return _words_rx_c(tuple(str(w) for w in (words or ())), bool(digits_follow))


@functools.lru_cache(maxsize=8192)   # the same word lists for every line of an import: built once
def _words_rx_c(words, digits_follow):
    ws = sorted({norm_text(w) for w in words if str(w).strip()}, key=len, reverse=True)
    stop = r"(?![A-Z])" if digits_follow else r"(?![A-Z0-9])"
    return "|".join(re.escape(w) + (stop if w[-1].isalnum() else "") for w in ws)


class Shapes:
    def __init__(self, rows):
        self.rows = []
        for i, r in enumerate(rows):
            r = dict(r)
            tpl = r.get("template") or ""
            parts = re.findall(r"\{(\d)(in)?\}", tpl)
            wre = _words_rx(r.get("words", []), True)
            if not parts or not wre:
                continue
            seps = ["/" if "/" in mid else "x" for mid in re.findall(r"\{\d(?:in)?\}([^{]*)(?=\{\d)", tpl)]
            body, seen = "", set()
            for k, (n, inch) in enumerate(parts):
                if n in seen:  # same number twice in our naziv ('MRE {1}x{1}x{2}': square mesh) – read it once
                    continue
                if seen:
                    body += SEP[seps[k - 1]]
                seen.add(n)
                body += INCH.format(i=n) if inch else "(?P<n%s>\\d+(?:[.,]\\d+)?)" % n
            parts = list(dict.fromkeys(parts))
            lead = r"^(?:(?:" + wre + r")\.?\s*:?\s*" + (r"|(?=DN\s*\d)" if any(p[1] for p in parts) else "") + r")"
            r["_rx"] = re.compile(lead + r"(?:T\s*=\s*|Ø\s*|FI\s*|M(?=\s*\d))?\s*" + body)
            ex = _words_rx(r.get("extra_words") or []) if (r.get("extra_add") or "").strip() else ""
            r["_ex"] = re.compile(r"(?<![A-Z0-9])(?:" + ex + r")") if ex else None
            off = _words_rx(r.get("extra_off_words") or []) if ex else ""
            r["_off"] = re.compile(r"(?<![A-Z0-9])(?:" + off + r")") if off else None
            mk = _words_rx(r.get("marks") or [])
            r["_mk"] = re.compile(r"(?<![A-Z0-9])(?:" + mk + r")") if mk else None
            r["_first"] = norm_text((r.get("words") or [""])[0])
            r["_parts"] = parts
            r["_i"] = i
            self.rows.append(r)

    @staticmethod
    def _inch(m, n):
        if m.group("dn" + n):
            return DN_INCH.get(int(m.group("dn" + n)), "DN" + m.group("dn" + n))
        v = m.group("fr" + n) or m.group("in" + n)
        return re.sub(r"\s+", " ", v.strip()).replace(".", ",")

    def parse(self, text, material_text=""):
        """Like _parse; when nothing matches, also without one or two leading words that only describe the shape
        ('Angle L50x50x6' -> 'L50x50x6', 'Round bar D30' -> 'D30')."""
        r = self._parse(text, material_text)
        if r:
            return r
        toks = norm_text(text).split()
        for i in (1, 2):
            if len(toks) > i and not any(ch.isdigit() for t in toks[:i] for ch in t):
                r = self._parse(" ".join(toks[i:]), material_text)
                if r:
                    return r
        return None

    def _parse(self, text, material_text=""):
        """-> dict(naziv, calc, shape, rest, alts) or None.
        alts = the other variant (with / without the extra addition) to try when the first is not in the base."""
        t0, mt = norm_text(text), norm_text(material_text)
        if "_lead_rx" not in self.__dict__:   # the same for every line: compiled once per shape table
            any_word = "|".join(filter(None, (_words_rx(r.get("words", []), True) for r in self.rows)))
            self._lead_rx = re.compile(r"^(?:(?:" + any_word + r")\.?\s*)+") if any_word else None
        lead_rx = self._lead_rx
        hits = []
        for r in self.rows:
            t, has_extra, decided = t0, False, False
            if r["_mk"] and (r["_mk"].search(t) or r["_mk"].search(mt)):
                # 'rebrasta pločevina 5' / 'Blech 3 gelocht' -> 'PL REB 5' / 'PL PER 3'
                t = re.sub(r"\s+", " ", r["_mk"].sub(" ", t)).strip()
                if lead_rx:
                    t = lead_rx.sub("", t).strip()
                t = (r["_first"] + " " + t).strip()
            if r["_off"]:  # explicitly without the addition ('varjena')
                if r["_off"].search(mt):
                    decided = True
                t2 = re.sub(r"\s+", " ", r["_off"].sub(" ", t)).strip()
                if t2 != t and r["_rx"].match(t2):
                    t, decided = t2, True
            if r["_ex"]:
                if r["_ex"].search(mt):
                    has_extra = decided = True
                t2 = r["_ex"].sub(" ", t)  # 'Rohr nahtlos 60,3x4' -> 'Rohr 60,3x4'
                t2 = re.sub(r"\s+", " ", t2).strip()
                if t2 != t and r["_rx"].match(t2):
                    t, has_extra, decided = t2, True, True
            m = r["_rx"].match(t)
            if not m:
                continue
            rest = t[m.end():]
            exact = not re.match(r"\s*[X*/]\s*\d", rest)
            hits.append((0 if exact else 1, r["_i"], r, m, rest, has_extra, decided))
        if not hits:
            return None
        hits.sort(key=lambda h: h[:2])
        _, _, r, m, rest, has_extra, decided = hits[0]
        vals = {}
        for n, inch in r["_parts"]:
            vals[n] = self._inch(m, n) if inch else num(m.group("n" + n))
        nums = [n for n, inch in r["_parts"] if not inch]
        if r.get("sort") and len(nums) >= 2 and vals[nums[1]] > vals[nums[0]]:
            vals[nums[0]], vals[nums[1]] = vals[nums[1]], vals[nums[0]]
        out = r["template"]
        for n, inch in r["_parts"]:
            v = vals[n]
            out = out.replace("{%s%s}" % (n, inch), v if inch else fmt_dim(v))
        out = re.sub(r"\s+", " ", out).strip()
        if out.upper().startswith("CEV P ") and len(nums) >= 2 and vals[nums[0]] == vals[nums[1]]:
            out = "CEV K " + out[6:]
        tm = re.match(r"^\s*(?:[X*]\s*[\d.,]+\s*)+", rest)
        trail = [num(x) for x in re.findall(r"[X*]\s*([\d.,]+)", tm.group(0))] if tm else []   # 'PL 2 x150x728' -> 150, 728
        rest = re.sub(r"^\s*([X*/]\s*[\d.,]+\s*)+", "", rest).strip()  # trailing dimensions
        add = (r.get("extra_add") or "").strip().upper()
        over = num(r.get("extra_over"))
        if add and not decided and over and nums and (vals[nums[-1]] or 0) > over:
            has_extra = True  # e.g. round pipe with wall over 5 mm is normally seamless (B)
        plain = out
        with_extra = (out + " " + add) if add else out
        alts = [] if not add else [plain if has_extra else with_extra]
        if out.upper().startswith("CEV D ") and len(nums) >= 2 and vals[nums[0]] in OD_INCH:
            inch = "CEV %sx%s" % (OD_INCH[vals[nums[0]]], fmt_dim(vals[nums[1]]))  # 33,7x3,25 = 1" pipe
            alts += [inch + " " + add if has_extra and add else inch]
        return {"naziv": with_extra if has_extra else plain, "calc": (r.get("calc") or "A").upper(),
                "shape": r.get("name", ""), "rest": rest, "trail": [x for x in trail if x],
                "alts": alts, "extra": has_extra, "decided": decided or not add,
                "family": r["template"].split("{")[0].strip() if r.get("family") else ""}


def default_shapes():
    import copy
    return copy.deepcopy(DEFAULT_SHAPES)


ACTIVE_SHAPES = Shapes(DEFAULT_SHAPES)


def set_shapes(rows):
    global ACTIVE_SHAPES
    ACTIVE_SHAPES = Shapes(rows)


def parse_shape(text):
    """Translate a drawing's name ('Flachstahl 50x8', 'Blech t=5', 'jeklo okroglo 40')
    into our naziv style ('_50x8', 'PL 5', 'D 40'). -> (naziv, calc) or (None, None)."""
    r = ACTIVE_SHAPES.parse(text)
    return (r["naziv"], r["calc"]) if r else (None, None)


def parse_shape_full(text, material_text=""):
    """-> (naziv, calc, shape name, rest of text, alternatives)"""
    r = ACTIVE_SHAPES.parse(text, material_text)
    if not r:
        return None, None, None, norm_text(text), []
    return r["naziv"], r["calc"], r["shape"], r["rest"], r["alts"]


def parse_shape_info(text, material_text=""):
    return ACTIVE_SHAPES.parse(text, material_text)


def split_material_from_name(text):
    """'Blech 15 S355J2' -> ('Blech 15', 'S355J2'). Leaves text alone if nothing trails."""
    t = str(text or "").strip()
    m = re.match(r"^(.*?\d(?:[.,]\d+)?(?:\s*[xX×/]\s*\d+(?:[.,]\d+)?)*)\s+([A-Za-z][\w.\-/ ]*)$", t)
    if m and not re.match(r"^(L|LG|LÄNGE)\s*=", m.group(2), re.I):
        return m.group(1).strip(), m.group(2).strip()
    return t, ""


# ---------------------------------------------------------------- new material helpers
def estimate_mass(naziv, density=7.85):
    """kg/m (A) or kg/m² (B) from our naziv; -> (mass, calc, exact)"""
    n = re.sub(r"\s+", " ", str(naziv or "").upper()).strip()
    rho = density or 7.85
    m = re.match(r"^PL\s*" + NUM, n)
    if m:
        return round(num(m.group(1)) * rho, 3), "B", True
    m = re.match(r"^D\s*" + NUM + r"\s*/\s*" + NUM, n)
    if m:
        a, b = num(m.group(1)), num(m.group(2))
        return round(math.pi / 4 * (a * a - b * b) * rho / 1000, 3), "A", True
    m = re.match(r"^D\s*" + NUM, n)
    if m:
        d = num(m.group(1))
        return round(math.pi / 4 * d * d * rho / 1000, 3), "A", True
    m = re.match(r"^K\s*" + NUM, n)
    if m:
        a = num(m.group(1))
        return round(a * a * rho / 1000, 3), "A", True
    m = re.match(r"^6\s*ROB\s*" + NUM, n)
    if m:
        s = num(m.group(1))
        return round(math.sqrt(3) / 2 * s * s * rho / 1000, 3), "A", True
    m = re.match(r"^_\s*" + NUM + X + NUM, n)
    if m:
        return round(num(m.group(1)) * num(m.group(2)) * rho / 1000, 3), "A", True
    m = re.match(r"^CEV\s+(\d+\s+\d/\d+|\d/\d+|\d+)\s*X\s*" + NUM, n)  # inch pipe 'CEV 1 1/4X3,25'
    if m and m.group(1).strip() in INCH_OD:
        d, s = INCH_OD[m.group(1).strip()], num(m.group(2))
        return round(math.pi * (d - s) * s * rho / 1000, 3), "A", True
    m = re.match(r"^CEV\s*[PK]\s*" + NUM + X + NUM + X + NUM, n)
    if m:
        a, b, s = num(m.group(1)), num(m.group(2)), num(m.group(3))
        return round((a * b - (a - 2 * s) * (b - 2 * s)) * rho / 1000, 3), "A", False
    m = re.match(r"^CEV\s*D?\s*" + NUM + X + NUM, n)
    if m:
        d, s = num(m.group(1)), num(m.group(2))
        return round(math.pi * (d - s) * s * rho / 1000, 3), "A", True
    m = re.match(r"^L\s*" + NUM + X + NUM + X + NUM, n)
    if m:
        a, b, s = num(m.group(1)), num(m.group(2)), num(m.group(3))
        return round((a + b - s) * s * rho / 1000, 3), "A", False
    m = re.match(r"^MRE\s*" + NUM + X + NUM + X + NUM, n)
    if m:  # woven mesh: two layers of wire, 1000/(w+d) wires per metre each way; crimp ignored -> check
        w, d = num(m.group(1)), num(m.group(3))
        if w + d <= 0:
            return None, "B", False
        return round(2 * math.pi / 4 * d * d * rho / (w + d), 3), "B", False
    if re.match(r"^(VIJAK|MATICA|PODLO|ZATIČ|ZATIC|SKOBA)", n):
        return None, "C", False
    return None, None, False


CATEGORY_RULES = [
    (r"^PL", "Pločevina"), (r"^D .*/.*BRON", "Bron cevi"), (r"BRON", "Bron palice"),
    (r"^MRE", "Vibro mreže"), (r"^D ", "Okroglo polno"), (r"^K ", "Kvadratno polno"), (r"^6 ROB", "Šestrobo"), (r"^_", "Lame"),
    (r"^CEV K", "Cevi kvadratne varjene"), (r"^CEV P", "Cevi pravokotne varjene"),
    (r"^CEV D .* B$", "Cevi okrogle brezšivne"), (r"^CEV", "Cevi okrogle varjene"),
    (r"^L ", "L kotniki enakokraki"), (r"^IPE", "IPE profili"), (r"^HEA", "HEA profili"),
    (r"^HEB", "HEB profili"), (r"^HEM", "HEM profili"), (r"^(UNP|UPE|U )", "U profili (UNP/UPS)"),
    (r"^(INP|I )", "INP profili"), (r"^(VIJAK|MATICA|PODLO|NAVOJNA)", "Vijačni material"),
]
SCRAP_BY_CATEGORY = {"Pločevina": 0.2, "Okroglo polno": 0.03, "Kvadratno polno": 0.03, "Šestrobo": 0.03,
                     "Lame": 0.03, "Vibro mreže": 0.3, "Bron palice": 0.03, "Bron cevi": 0.03, "Vijačni material": 0.015}


def guess_category(naziv):
    n = re.sub(r"\s+", " ", str(naziv or "").upper()).strip()
    for rx, cat in CATEGORY_RULES:
        if re.search(rx, n):
            return cat
    return ""


def guess_scrap(category, calc):
    if category in SCRAP_BY_CATEGORY:
        return SCRAP_BY_CATEGORY[category]
    return {"A": 0.045, "B": 0.2, "C": 0.015}.get(calc, 0.045)


def short_from_old(name, grade, en, din):
    """Display code (Mat.) for materials converted from the old Excel base."""
    n = str(name or "").upper()
    t = " ".join(str(x or "") for x in (grade, en, din)).upper()
    if re.search(r"\sH$", n) or "HARDOX" in t:
        return "HARDOX"
    if "BRON" in n or "BRON" in t:
        return "BRON"
    if re.search(r"(\sMN$|-MN)", n) or "X120" in t or "MN12" in t:
        return "MN12"
    if "50MN7" in t:
        return "MN7"
    if re.search(r"\sIN$", n) or "INOX" in t or "CRNI" in t:
        return "INOX"
    if "OCR" in n or "OCR" in t:
        return "OCR"
    if "C45" in t or "C 45" in t:
        return "C45"
    if "P265" in t or "KOTLOV" in t:
        return "KOT"
    if "C15" in t or "16MNCR5" in t or "20MNCR5" in t:
        return "CEM"
    if "42CRMO4" in t:
        return "42CrMo4"
    if "S355" in t or "ST 52" in t or "ST52" in t:
        return "ST52"
    if "DX51" in t or "CINK" in t:
        return "CINK"
    if "DC0" in t or "MEHKO" in t:
        return "DC01"
    if "S235" in t or "37-2" in t or "KONSTR" in t:
        return "ST37"
    return ""
