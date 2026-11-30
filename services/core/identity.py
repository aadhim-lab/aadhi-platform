"""Account, session and organization membership operations."""
import hashlib
import secrets
import time
import uuid
from .storage import connection
from .security import hash_password, verify_password

def register(email, password, tenant_name, path=None):
    email = email.strip().lower()
    tenant_name = tenant_name.strip()
    if not email or "@" not in email or len(email)>254 or not 1<=len(tenant_name)<=120:
        raise ValueError("Invalid registration")
    uid, tid = str(uuid.uuid4()), str(uuid.uuid4())
    password_hash = hash_password(password)
    with connection(path) as db:
        db.execute("INSERT INTO tenants(id,name) VALUES (?,?)",(tid,tenant_name))
        db.execute("INSERT INTO users(id,email,password_hash) VALUES (?,?,?)",(uid,email,password_hash))
        db.execute("INSERT INTO memberships VALUES (?,?,?)",(tid,uid,"owner"))
    return {"user_id":uid,"tenant_id":tid}

def login(email,password,path=None):
    with connection(path) as db:
        row=db.execute("SELECT id,password_hash FROM users WHERE email=?",(email.strip().lower(),)).fetchone()
        if not row or not verify_password(password,row["password_hash"]):
            return None
        token=secrets.token_urlsafe(32)
        db.execute("INSERT INTO sessions VALUES (?,?,?)",(digest(token),row["id"],int(time.time())+3600))
        return token

def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()

def authenticate(token,path=None):
    with connection(path) as db:
        row=db.execute("SELECT user_id FROM sessions WHERE token_hash=? AND expires_at>?",(digest(token),int(time.time()))).fetchone()
        return row["user_id"] if row else None

def logout(token,path=None):
    with connection(path) as db:
        db.execute("DELETE FROM sessions WHERE token_hash=?",(digest(token),))

def require_membership(db,user_id,tenant_id):
    row=db.execute("SELECT role FROM memberships WHERE user_id=? AND tenant_id=?",(user_id,tenant_id)).fetchone()
    if not row:
        raise PermissionError("Tenant access denied")
    return row["role"]


def list_members(user_id, tenant_id):
    with connection() as db:
        if require_membership(db,user_id,tenant_id) not in ("owner","admin"):
            raise PermissionError("Team access denied")
        rows=db.execute(
            """SELECT u.email,m.role FROM memberships m JOIN users u ON u.id=m.user_id
               WHERE m.tenant_id=? ORDER BY u.email""",
            (tenant_id,),
        )
        return [dict(row) for row in rows]


def change_member_role(actor_id, tenant_id, email, role):
    if role not in ("member","admin"):
        raise ValueError("Unsupported role")
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if require_membership(db,actor_id,tenant_id)!="owner":
            raise PermissionError("Organization owner required")
        member=db.execute(
            """SELECT m.user_id,m.role FROM memberships m JOIN users u ON u.id=m.user_id
               WHERE m.tenant_id=? AND u.email=?""",
            (tenant_id,email.strip().lower()),
        ).fetchone()
        if not member:
            raise LookupError("Team member not found")
        if member["role"]=="owner":
            raise PermissionError("Owner membership is protected")
        db.execute(
            "UPDATE memberships SET role=? WHERE tenant_id=? AND user_id=?",
            (role,tenant_id,member["user_id"]),
        )
