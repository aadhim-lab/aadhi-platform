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
        if member["role"]==role:
            return
        db.execute(
            "UPDATE memberships SET role=? WHERE tenant_id=? AND user_id=?",
            (role,tenant_id,member["user_id"]),
        )
        _record_team_event(db,tenant_id,actor_id,email.strip().lower(),"role_changed",member["role"],role)


def create_invitation(owner_id, tenant_id, email):
    email=email.strip().lower()
    if not email or "@" not in email or len(email)>254:
        raise ValueError("Invalid invitation email")
    code=secrets.token_urlsafe(32)
    expires_at=int(time.time())+86400
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if require_membership(db,owner_id,tenant_id)!="owner":
            raise PermissionError("Organization owner required")
        if db.execute(
            """SELECT 1 FROM memberships m JOIN users u ON u.id=m.user_id
               WHERE m.tenant_id=? AND u.email=?""",
            (tenant_id,email),
        ).fetchone():
            raise ValueError("Account is already a member")
        db.execute(
            """INSERT INTO team_invitations(tenant_id,email,token_hash,expires_at) VALUES (?,?,?,?)
               ON CONFLICT(tenant_id,email) DO UPDATE SET
               token_hash=excluded.token_hash,expires_at=excluded.expires_at""",
            (tenant_id,email,digest(code),expires_at),
        )
        _record_team_event(db,tenant_id,owner_id,email,"invitation_issued")
    return {"code":code,"expires_at":expires_at}


def accept_invitation(user_id, code):
    token_hash=digest(code.strip())
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        invitation=db.execute(
            """SELECT i.tenant_id,i.email FROM team_invitations i JOIN users u ON u.email=i.email
               WHERE u.id=? AND i.token_hash=? AND i.expires_at>?""",
            (user_id,token_hash,int(time.time())),
        ).fetchone()
        if not invitation:
            raise LookupError("Invitation is invalid or expired")
        tenant_id=invitation["tenant_id"]
        db.execute(
            """INSERT INTO memberships(tenant_id,user_id,role) VALUES (?,?,'member')
               ON CONFLICT(tenant_id,user_id) DO NOTHING""",
            (tenant_id,user_id),
        )
        db.execute("DELETE FROM team_invitations WHERE token_hash=?",(token_hash,))
        _record_team_event(db,tenant_id,user_id,invitation["email"],"invitation_accepted")
    return {"tenant_id":tenant_id}


def list_invitations(owner_id, tenant_id):
    with connection() as db:
        if require_membership(db,owner_id,tenant_id)!="owner":
            raise PermissionError("Organization owner required")
        rows=db.execute(
            """SELECT email,expires_at FROM team_invitations
               WHERE tenant_id=? AND expires_at>? ORDER BY expires_at,email""",
            (tenant_id,int(time.time())),
        )
        return [dict(row) for row in rows]


def revoke_invitation(owner_id, tenant_id, email):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if require_membership(db,owner_id,tenant_id)!="owner":
            raise PermissionError("Organization owner required")
        email=email.strip().lower()
        result=db.execute("DELETE FROM team_invitations WHERE tenant_id=? AND email=?",(tenant_id,email))
        if result.rowcount:
            _record_team_event(db,tenant_id,owner_id,email,"invitation_revoked")


def _record_team_event(db, tenant_id, actor_id, target_email, action, previous_role=None, new_role=None):
    db.execute(
        """INSERT INTO team_audit(id,tenant_id,actor_id,target_email,action,previous_role,new_role,occurred_at)
           VALUES (?,?,?,?,?,?,?,?)""",
        (str(uuid.uuid4()),tenant_id,actor_id,target_email,action,previous_role,new_role,int(time.time()*1000)),
    )


def list_team_events(owner_id, tenant_id):
    with connection() as db:
        if require_membership(db,owner_id,tenant_id)!="owner":
            raise PermissionError("Organization owner required")
        rows=db.execute(
            """SELECT u.email AS actor_email,a.target_email,a.action,a.previous_role,a.new_role,a.occurred_at
               FROM team_audit a JOIN users u ON u.id=a.actor_id
               WHERE a.tenant_id=? ORDER BY a.occurred_at DESC,a.id DESC LIMIT 50""",
            (tenant_id,),
        )
        return [dict(row) for row in rows]
