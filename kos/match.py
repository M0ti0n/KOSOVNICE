"""Searching the material base and matching imported rows to it."""
import re

from . import recog
from .repo import nkey


def words(s):
    s = (s or "").upper().replace("×", "X").replace("Ø", "D ").replace(",", ".")
    return re.sub(r"\s+", " ", s).strip()


def alnum(s):
    return re.sub(r"[^0-9A-Z]", "", str(s or "").upper().replace(",", ""))


def grade_score(m, text):
    """How well the drawing's material text fits a database row's steel (for duplicate names)."""
    g = alnum(text)
    if len(g) < 2:
        return 0
    best = 0
    for k in ("grade", "en", "din", "wnr", "mat_short"):
        f = alnum(m.get(k))
        if len(f) < 2:
            continue
        if f == g:
            best = max(best, 3)
        elif g in f or f in g:
            best = max(best, 2)
    return best


# Galvanised: drawings mark it with Zn (or the words below). Without a mark the black one is meant.
ZINC_RX = re.compile(r"(?<![A-Z0-9])(T?ZN|ZNK|ZN\d+|FEUERVERZINKT|VERZINKT|GALVANI[SZ]\w*|HDG|SENDZIMIR|"
                     r"POCINKAN\w*|CINKAN\w*|VROCE CINKAN\w*|ZINC\w*)(?![A-Z])")


def is_zinc_text(text):
    return bool(ZINC_RX.search(recog.deacc(text).replace("-", " ")))


def is_zinc_material(m):
    return any(re.search(r"CINK|POCINK|ZINK|ZN\b", recog.deacc(m.get(k) or ""))
               for k in ("grade", "mat_short", "name", "note"))


class Matcher:
    def __init__(self, materials, groups):
        self.groups = groups
        self.mats = materials
        self.by_key = {}
        for m in materials:
            self.by_key.setdefault(nkey(m["name"]), []).append(m)
            m["_hay"] = " ".join(words(m.get(k) or "") for k in ("name", "ident", "mat_short", "grade", "en", "category", "alt"))
            m["_compact"] = m["_hay"].replace(" ", "")

    def search(self, query, limit=30):
        base, _, shape, rest, _ = recog.parse_shape_full(query)
        if base and recog.norm_text(base) != recog.norm_text(query):
            g, _, fallback = self.groups.classify(rest) if rest else (None, None, True)
            target = self.groups.compose(base, g) if rest and not fallback else (base + " " + rest).strip()
            first = self._search(target, limit)
            seen = {m["id"] for m in first}
            return (first + [m for m in self._search(query, limit) if m["id"] not in seen])[:limit]
        return self._search(query, limit)

    def _search(self, query, limit=30):
        q = words(query)
        if not q:
            return []
        toks = q.split(" ")
        qk = nkey(query)
        out = []
        for m in self.mats:
            if not all(t in m["_hay"] or t in m["_compact"] for t in toks):
                continue
            key = nkey(m["name"])
            rank = 0 if key == qk else 1 if key.startswith(qk) else 2 if key.startswith(nkey(toks[0])) else 3
            name_words = set(words(m["name"] + " " + (m.get("mat_short") or "")).replace("X", " ").split())
            miss = 0.0
            for t in toks:
                if t in name_words:
                    continue
                if any(w.startswith(t) for w in name_words) or (not t[0].isdigit() and t.replace("X", "") in key):
                    miss += 0.5
                else:
                    miss += 1
            out.append((miss, rank, len(m["name"]), m["name"], m["id"], m))
        out.sort(key=lambda t: t[:5])
        return [t[5] for t in out[:limit]]

    def match_row(self, naziv_text, material_text):
        """Imported row -> proposal; the same name and material again (a long list repeats them) from memory."""
        import copy
        key = (naziv_text or "", material_text or "")
        memo = self.__dict__.setdefault("_memo", {})
        if key not in memo:
            if len(memo) > 20000:
                memo.clear()
            memo[key] = self._match_row(naziv_text, material_text)
        return copy.deepcopy(memo[key])

    def _match_row(self, naziv_text, material_text):
        """Imported row -> proposal.
        Steps: translate the drawing's name to our style (parse_shape), add the
        suffix from the material column (recognition groups), look it up."""
        raw = (naziv_text or "").strip()
        mat = (material_text or "").strip()
        if not mat:
            raw2, mat2 = recog.split_material_from_name(raw)
            if mat2 and self.groups.classify(mat2)[0] and not self.groups.classify(mat2)[2]:
                raw, mat = raw2, mat2
        base, calc, shape, rest, alts = recog.parse_shape_full(raw, mat)
        if base and rest and not mat:
            mat = rest
        if not base:
            base = re.sub(r"\s+", " ", raw.upper()).strip()
        mat_cls = re.sub(r"\s+", " ", ZINC_RX.sub(" ", recog.deacc(mat).replace("-", " "))).strip() if is_zinc_text(mat) else mat
        g, hit, fallback = self.groups.classify(mat_cls)
        target = self.groups.compose(base, g)
        cands = self.by_key.get(nkey(target), [])
        # name already carries a suffix (e.g. drawing says 'PL 10 MN')? try as typed too
        if not cands and nkey(base) != nkey(raw):
            cands = self.by_key.get(nkey(raw), [])
        notice = self.groups.notice_for(g, mat)
        if not cands:  # e.g. drawing does not say 'brezšivna' but only 'CEV D .. B' is in the base (or the opposite)
            for alt in alts:
                c2 = self.by_key.get(nkey(self.groups.compose(alt, g)), [])
                if c2:
                    target, cands = self.groups.compose(alt, g), c2
                    if re.match(r"^CEV (?!D )", alt.upper()):  # mm size translated to an inch pipe – a guess
                        notice = (notice + " · " if notice else "") + f"na risbi ni točno tako – predlagam {target}, preveri"
                    else:  # only one variant (seamless / welded, SV / plain) exists in the base
                        notice = (notice + " · " if notice else "") + f"v bazi je samo {target}"
                    break
        pi = recog.parse_shape_info(raw, mat) if base else None
        fam = (pi or {}).get("family", "")
        if fam and not cands:  # special sheet: offer the whole family, closest first
            fk = nkey(fam)
            tk = nkey(target)
            family = [m for m in self.mats if nkey(m["name"]).startswith(fk)]
            family.sort(key=lambda m: (not nkey(m["name"]).startswith(tk), nkey(m["name"])))
            if family:
                notice = (notice + " · " if notice else "") + f"posebna pločevina – izberi točno vrsto ({fam} …)"
                info = {"target": target, "shape": shape or "", "group": g["name"] if g else "",
                        "color": (g or {}).get("color") or "", "fallback": False, "notice": notice}
                return family[0], "ambiguous", family, info
        info = {"target": target, "shape": shape or "", "group": g["name"] if g else "", "color": (g or {}).get("color") or "",
                "fallback": fallback and bool(mat_cls), "notice": notice}
        # drawing did not say seamless/welded and both variants are in the base -> let the user pick
        pi = recog.parse_shape_info(raw, mat) if base else None
        if cands and pi and not pi["decided"]:
            for alt in alts:
                if nkey(self.groups.compose(alt, g)) == nkey(target):
                    continue
                c2 = self.by_key.get(nkey(self.groups.compose(alt, g)), [])
                if c2:
                    notice = (notice + " · " if notice else "") + f"risba ne pove – v bazi je tudi {self.groups.compose(alt, g)}, preveri"
                    info["notice"] = notice
                    return cands[0], "ambiguous", cands + c2, info
        if len(cands) == 1:
            return cands[0], ("ambiguous" if "predlagam" in notice else "ok"), cands, info
        if len(cands) > 1:  # black vs galvanised twins: decide by the Zn marking on the drawing
            zn = is_zinc_text(naziv_text) or is_zinc_text(material_text)
            same = [c for c in cands if is_zinc_material(c) == zn]
            if same and len(same) < len(cands):
                cands = same
                info["zinc"] = zn
                if len(cands) == 1:
                    return cands[0], "ok", cands, info
        if cands:
            scored = sorted(cands, key=lambda m: (-grade_score(m, mat), not m.get("ident"), m["id"]))
            top = grade_score(scored[0], mat)
            if top > 0 and sum(1 for m in scored if grade_score(m, mat) == top) == 1:
                return scored[0], "ok", scored, info
            return scored[0], "ambiguous", scored, info
        return None, "unknown", self.search(target, limit=8) or self.search(base, limit=8), info
