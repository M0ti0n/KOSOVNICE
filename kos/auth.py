"""Users and sign-in (Administracija), like GNEZDO: the admin adds users (a name, a password if wanted); every
API call needs a signed-in user. A database without users gets one: Admin, an admin without a password – sign
in as Admin and give it a password in KOSOVNICE → Administracija.

Passwords are kept only as a salted PBKDF2-SHA256 hash. A sign-in is a signed cookie (user id, the user's stamp,
expiry) that lasts 30 days in that browser, renewed while used. Changing a user's name, password or admin right
gives the user a new stamp, which ends every sign-in made before it.
"""
import base64
import hashlib
import hmac
import secrets
import threading
import time

from .db import now

# guessing passwords: after ACCOUNT_TRIES wrong ones for a name (or IP_TRIES from one computer) within WINDOW
# seconds, that name / computer waits LOCK seconds; wrong answers for one name are handled one at a time
ACCOUNT_TRIES, IP_TRIES, WINDOW, LOCK = 5, 20, 600, 300


class TooManyTries(Exception):
    def __init__(self, seconds):
        self.seconds = max(1, int(seconds))
        super().__init__(f"Preveč napačnih poskusov – poskusi znova čez {max(1, round(self.seconds / 60))} min.")

DEFAULT_ADMIN = "Admin"
ITERATIONS = 100_000
COOKIE = "kos_auth"
LIFETIME = 30 * 24 * 3600
RENEW_AFTER = 15 * 24 * 3600      # renew the cookie once half of it has passed


def hash_password(pw):
    salt = secrets.token_bytes(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, ITERATIONS, 32)
    return f"pbkdf2-sha256${ITERATIONS}${base64.b64encode(salt).decode()}${base64.b64encode(h).decode()}"


def verify_password(pw, stored):
    try:
        kind, it, salt, want = stored.split("$")
        if kind != "pbkdf2-sha256":
            return False
        want = base64.b64decode(want)
        got = hashlib.pbkdf2_hmac("sha256", (pw or "").encode("utf-8"), base64.b64decode(salt), int(it), len(want))
        return hmac.compare_digest(got, want)
    except (ValueError, TypeError):
        return False


def new_stamp():
    return secrets.token_hex(16)


def clean_name(n):
    n = " ".join(str(n or "").split())
    return n if 0 < len(n) <= 60 else None


class Users:
    def __init__(self, db, repo):
        self.db, self.repo = db, repo
        self._fails, self._locked, self._mx, self._name_locks = {}, {}, threading.Lock(), {}

    def _wait_left(self, keys):
        t = time.time()
        with self._mx:
            return max([self._locked.get(k, 0) - t for k in keys] + [0])

    def _fail(self, key, limit):
        t = time.time()
        with self._mx:
            lst = [x for x in self._fails.get(key, []) if t - x < WINDOW] + [t]
            self._fails[key] = lst
            if len(lst) >= limit:
                self._locked[key] = t + LOCK
                self._fails[key] = []

    def _name_lock(self, key):
        with self._mx:
            return self._name_locks.setdefault(key, threading.Lock())

    # ------------------------------------------------------------ setup
    def secret(self):
        s = self.repo.setting("auth_secret")
        if not s:
            s = secrets.token_hex(32)
            with self.db.transaction():
                self.repo.set_setting("auth_secret", s)
        return s.encode()

    def ensure_admin(self):
        """A database without users gets Admin (an admin, no password)."""
        if self.db.one("SELECT id FROM users"):
            return False
        with self.db.transaction():
            self.db.insert("users", {"name": DEFAULT_ADMIN, "name_key": DEFAULT_ADMIN.lower(), "pw_hash": "",
                                     "is_admin": 1, "stamp": new_stamp(), "created": now(), "last_signin": ""})
        print(f"Dodan uporabnik {DEFAULT_ADMIN} (skrbnik, brez gesla): prijavi se kot {DEFAULT_ADMIN} in mu v "
              f"KOSOVNICE → Administracija nastavi geslo.")
        return True

    # ------------------------------------------------------------ lookups
    def get(self, uid):
        return self.db.one("SELECT * FROM users WHERE id=?", (uid,))

    def by_name(self, name):
        return self.db.one("SELECT * FROM users WHERE name_key=?", ((name or "").strip().lower(),))

    def all(self):
        return sorted(self.db.q("SELECT * FROM users"), key=lambda u: u["name"].lower())

    @staticmethod
    def view(u):
        return {"id": u["id"], "name": u["name"], "is_admin": bool(u["is_admin"]), "has_password": bool(u["pw_hash"]),
                "created": u["created"], "last_signin": u["last_signin"] or ""}

    def default_admin_open(self):
        u = self.by_name(DEFAULT_ADMIN)
        return bool(u and u["is_admin"] and not u["pw_hash"])

    # ------------------------------------------------------------ cookie
    def token(self, u):
        exp = int(time.time()) + LIFETIME
        body = f"{u['id']}.{u['stamp']}.{exp}"
        sig = hmac.new(self.secret(), body.encode(), hashlib.sha256).hexdigest()[:40]
        return f"{body}.{sig}"

    def from_token(self, tok):
        """The user of a valid sign-in, and whether its cookie should be renewed; (None, False) otherwise."""
        try:
            uid, stamp, exp, sig = (tok or "").split(".")
            body = f"{uid}.{stamp}.{exp}"
            good = hmac.new(self.secret(), body.encode(), hashlib.sha256).hexdigest()[:40]
            if not hmac.compare_digest(sig, good) or int(exp) < time.time():
                return None, False
            u = self.get(int(uid))
            if not u or not hmac.compare_digest(u["stamp"] or "", stamp):
                return None, False
            return u, int(exp) - time.time() < LIFETIME - RENEW_AFTER
        except (ValueError, TypeError):
            return None, False

    @staticmethod
    def cookie(tok, clear=False):
        if clear:
            return f"{COOKIE}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax"
        return f"{COOKIE}={tok}; Path=/; Max-Age={LIFETIME}; HttpOnly; SameSite=Lax"

    # ------------------------------------------------------------ actions
    def sign_in(self, name, password, ip=""):
        key, ipk = "n:" + (clean_name(name) or "").casefold(), "ip:" + (ip or "")
        left = self._wait_left([key, ipk])
        if left > 0:
            raise TooManyTries(left)
        with self._name_lock(key):   # parallel guesses for one name wait for each other
            left = self._wait_left([key, ipk])
            if left > 0:
                raise TooManyTries(left)
            u = self.by_name(clean_name(name) or "")
            if not u or (u["pw_hash"] and not verify_password(password or "", u["pw_hash"])):
                time.sleep(0.5)   # slows down guessing
                self._fail(key, ACCOUNT_TRIES)
                if ip:
                    self._fail(ipk, IP_TRIES)
                return None
            with self._mx:
                self._fails.pop(key, None)
        with self.db.transaction():
            self.db.exec("UPDATE users SET last_signin=? WHERE id=?", (now(), u["id"]))
        return self.get(u["id"])

    def set_own_password(self, u, current, password):
        from .repo import AppError
        if u["pw_hash"] and not verify_password(current or "", u["pw_hash"]):
            raise AppError("Trenutno geslo ni pravo.")
        with self.db.transaction():
            self.db.exec("UPDATE users SET pw_hash=?, stamp=? WHERE id=?",
                         (hash_password(password) if password else "", new_stamp(), u["id"]))
            self.repo.log("uporabnik", u["id"], u["name"], "geslo spremenjeno" if password else "geslo odstranjeno")
        return self.get(u["id"])

    def add(self, data, who):
        from .repo import AppError
        name = clean_name(data.get("name"))
        if not name:
            raise AppError("Vpiši ime (do 60 znakov).")
        pw = data.get("password") or ""
        with self.db.transaction():
            if self.by_name(name):   # inside the transaction: two admins adding the same name at once get one
                raise AppError(f"Uporabnik {name} že obstaja.")
            uid = self.db.insert("users", {"name": name, "name_key": name.lower(), "pw_hash": hash_password(pw) if pw else "",
                                           "is_admin": 1 if data.get("is_admin") else 0, "stamp": new_stamp(),
                                           "created": now(), "last_signin": ""})
            self.repo.log("uporabnik", uid, who, f"dodan uporabnik {name}" + (" (skrbnik)" if data.get("is_admin") else ""))
        return self.get(uid)

    def update(self, uid, data, who):
        from .repo import AppError
        u = self.get(uid)
        if not u:
            raise AppError("Uporabnik ne obstaja.")
        sets, notes = {}, []
        if data.get("name") is not None:
            name = clean_name(data.get("name"))
            if not name:
                raise AppError("Vpiši ime (do 60 znakov).")
            other = self.by_name(name)
            if other and other["id"] != uid:
                raise AppError(f"Uporabnik {name} že obstaja.")
            if name != u["name"]:
                sets.update(name=name, name_key=name.lower())
                notes.append(f"preimenovan {u['name']} → {name}")
        if data.get("is_admin") is not None and bool(data["is_admin"]) != bool(u["is_admin"]):
            if not data["is_admin"] and not self.db.one("SELECT id FROM users WHERE is_admin=1 AND id<>?", (uid,)):
                raise AppError("Zadnji skrbnik ostane skrbnik.")
            sets["is_admin"] = 1 if data["is_admin"] else 0
            notes.append("je skrbnik" if data["is_admin"] else "ni več skrbnik")
        if data.get("clear_password"):
            sets["pw_hash"] = ""
            notes.append("geslo odstranjeno")
        elif data.get("password"):
            sets["pw_hash"] = hash_password(data["password"])
            notes.append("geslo nastavljeno")
        if sets:
            sets["stamp"] = new_stamp()   # signed in with the old name / rights / password: signed out
            with self.db.transaction():
                if "name" in sets:
                    other = self.by_name(sets["name"])
                    if other and other["id"] != uid:
                        raise AppError(f"Uporabnik {sets['name']} že obstaja.")
                if sets.get("is_admin") == 0 and not self.db.one("SELECT id FROM users WHERE is_admin=1 AND id<>?", (uid,)):
                    raise AppError("Zadnji skrbnik ostane skrbnik.")
                self.db.exec("UPDATE users SET " + ", ".join(f"{k}=?" for k in sets) + " WHERE id=?", (*sets.values(), uid))
                self.repo.log("uporabnik", uid, who, f"{u['name']}: " + ", ".join(notes))
        return self.get(uid)

    def remove(self, uid, who):
        from .repo import AppError
        u = self.get(uid)
        if not u:
            raise AppError("Uporabnik ne obstaja.")
        if u["is_admin"] and not self.db.one("SELECT id FROM users WHERE is_admin=1 AND id<>?", (uid,)):
            raise AppError("Zadnjega skrbnika ni mogoče odstraniti.")
        with self.db.transaction():
            if u["is_admin"] and not self.db.one("SELECT id FROM users WHERE is_admin=1 AND id<>?", (uid,)):
                raise AppError("Zadnjega skrbnika ni mogoče odstraniti.")
            self.db.exec("DELETE FROM users WHERE id=?", (uid,))
            self.db.exec("DELETE FROM mcp_tokens WHERE user_id=?", (uid,))   # their AI access keys go too
            self.repo.log("uporabnik", uid, who, f"odstranjen uporabnik {u['name']}")

    def reset_passwords(self, name=None):
        """--reset-password on the server: remove the password of one user, or of every admin."""
        rows = [self.by_name(name)] if name else self.db.q("SELECT * FROM users WHERE is_admin=1")
        rows = [u for u in rows if u]
        with self.db.transaction():
            for u in rows:
                self.db.exec("UPDATE users SET pw_hash='', stamp=? WHERE id=?", (new_stamp(), u["id"]))
                self.repo.log("uporabnik", u["id"], "strežnik", f"{u['name']}: geslo odstranjeno (--reset-password)")
        return [u["name"] for u in rows]
