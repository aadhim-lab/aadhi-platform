"""Account, session and organization membership operations."""
import hashlib
import os
import secrets
import time
import uuid
from .storage import connection
from .security import hash_password, verify_password

# Roles, from most to least access. Viewer is read-only; billing manages the plan and invoices only.
ROLES = ("owner", "admin", "member", "billing", "viewer")
INVITABLE = {"owner": ("admin", "member", "billing", "viewer"), "admin": ("member", "viewer")}
PERMISSIONS = {
    "owner":   {"read", "write", "approve", "manage_team", "invite", "manage_roles", "billing", "environment", "delete_org"},
    "admin":   {"read", "write", "approve", "manage_team", "invite", "billing", "environment"},
    "member":  {"read", "write"},
    "billing": {"read", "billing"},
    "viewer":  {"read"},
}


def can(role, permission):
    return permission in PERMISSIONS.get(role or "", set())


def session_idle_seconds():
    """Idle time before a session expires. Every authenticated request renews it (sliding expiry)."""
    try:
        return max(900, int(float(os.environ.get("AADHI_SESSION_IDLE_HOURS", "12")) * 3600))
    except ValueError:
        return 12 * 3600


def session_max_seconds():
    """Absolute lifetime of a session, however active, before the person signs in again."""
    try:
        return max(session_idle_seconds(), int(float(os.environ.get("AADHI_SESSION_MAX_DAYS", "30")) * 86400))
    except ValueError:
        return 30 * 86400


def register(email, password, tenant_name, path=None, accepted_terms=None, create_tenant=True):
    email = email.strip().lower()
    tenant_name = (tenant_name or "").strip()
    if not email or "@" not in email or len(email)>254 or (create_tenant and not 1<=len(tenant_name)<=120):
        raise ValueError("Invalid registration")
    uid, tid = str(uuid.uuid4()), (str(uuid.uuid4()) if create_tenant else None)
    password_hash = hash_password(password)
    with connection(path) as db:
        if create_tenant:
            db.execute("INSERT INTO tenants(id,name) VALUES (?,?)",(tid,tenant_name))
        db.execute("INSERT INTO users(id,email,password_hash) VALUES (?,?,?)",(uid,email,password_hash))
        if accepted_terms:
            db.execute("UPDATE users SET terms_version=?,terms_accepted_at=? WHERE id=?",(accepted_terms,int(time.time()),uid))
        if create_tenant:
            db.execute("INSERT INTO memberships(tenant_id,user_id,role) VALUES (?,?,?)",(tid,uid,"owner"))
    return {"user_id":uid,"tenant_id":tid}

def login(email,password,path=None):
    with connection(path) as db:
        row=db.execute("SELECT id,password_hash,suspended_at FROM users WHERE email=?",(email.strip().lower(),)).fetchone()
        if not row or not verify_password(password,row["password_hash"]):
            return None
        if row["suspended_at"]:
            raise PermissionError("This account is suspended. Contact Aadhi support.")
        token=secrets.token_urlsafe(32)
        now=int(time.time())
        db.execute("UPDATE users SET last_login_at=? WHERE id=?",(now,row["id"]))
        db.execute("INSERT INTO sessions(token_hash,user_id,expires_at,issued_at) VALUES (?,?,?,?)",
                   (digest(token),row["id"],now+session_idle_seconds(),now))
        return token

def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()

def authenticate(token,path=None):
    """The user for a live session token. Activity extends the session up to its absolute lifetime."""
    now=int(time.time())
    with connection(path) as db:
        row=db.execute("SELECT user_id,expires_at,issued_at FROM sessions WHERE token_hash=? AND expires_at>?",(digest(token),now)).fetchone()
        if not row:
            return None
        idle=session_idle_seconds()
        limit=(row["issued_at"] or now)+session_max_seconds()
        renewed=min(now+idle,limit)
        # Write at most about once a minute per session, not on every request.
        if renewed-row["expires_at"]>60:
            db.execute("UPDATE sessions SET expires_at=? WHERE token_hash=?",(renewed,digest(token)))
        return row["user_id"]

def session_info(token,path=None):
    with connection(path) as db:
        row=db.execute("SELECT expires_at,issued_at FROM sessions WHERE token_hash=?",(digest(token),)).fetchone()
    if not row:
        return None
    now=int(time.time())
    return {"expires_in":max(0,row["expires_at"]-now),
            "max_expires_at":(row["issued_at"] or now)+session_max_seconds(),
            "idle_timeout":session_idle_seconds()}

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
        if not can(require_membership(db,user_id,tenant_id),"manage_team"):
            raise PermissionError("Team access denied")
        rows=db.execute(
            """SELECT u.email,m.role FROM memberships m JOIN users u ON u.id=m.user_id
               WHERE m.tenant_id=? ORDER BY u.email""",
            (tenant_id,),
        )
        return [dict(row) for row in rows]


def change_member_role(actor_id, tenant_id, email, role):
    if role not in ROLES or role=="owner":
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


def remove_member(actor_id, tenant_id, email):
    """Owners remove anyone but an owner; admins remove members and viewers. Their sessions stay, access goes."""
    email=email.strip().lower()
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        actor_role=require_membership(db,actor_id,tenant_id)
        member=db.execute(
            """SELECT m.user_id,m.role FROM memberships m JOIN users u ON u.id=m.user_id
               WHERE m.tenant_id=? AND u.email=?""",(tenant_id,email)).fetchone()
        if not member:
            raise LookupError("Team member not found")
        if member["role"]=="owner":
            raise PermissionError("Owner membership is protected")
        if member["role"] not in INVITABLE.get(actor_role,()):
            raise PermissionError("You cannot remove this teammate")
        if member["user_id"]==actor_id:
            raise PermissionError("Use leave organization instead")
        db.execute("DELETE FROM memberships WHERE tenant_id=? AND user_id=?",(tenant_id,member["user_id"]))
        _record_team_event(db,tenant_id,actor_id,email,"member_removed",member["role"],None)


def transfer_ownership(actor_id, tenant_id, email):
    """Make a teammate the owner; the current owner becomes an admin."""
    email=email.strip().lower()
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if require_membership(db,actor_id,tenant_id)!="owner":
            raise PermissionError("Organization owner required")
        member=db.execute(
            """SELECT m.user_id,m.role FROM memberships m JOIN users u ON u.id=m.user_id
               WHERE m.tenant_id=? AND u.email=?""",(tenant_id,email)).fetchone()
        if not member:
            raise LookupError("Team member not found")
        if member["user_id"]==actor_id:
            return
        db.execute("UPDATE memberships SET role='owner' WHERE tenant_id=? AND user_id=?",(tenant_id,member["user_id"]))
        db.execute("UPDATE memberships SET role='admin' WHERE tenant_id=? AND user_id=?",(tenant_id,actor_id))
        _record_team_event(db,tenant_id,actor_id,email,"ownership_transferred",member["role"],"owner")


def create_invitation(owner_id, tenant_id, email, role="member"):
    email=email.strip().lower()
    if not email or "@" not in email or len(email)>254:
        raise ValueError("Invalid invitation email")
    if role not in ROLES or role=="owner":
        raise ValueError("Unsupported role")
    code=secrets.token_urlsafe(32)
    expires_at=int(time.time())+invitation_seconds()
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        actor_role=require_membership(db,owner_id,tenant_id)
        if not can(actor_role,"invite"):
            raise PermissionError("Organization owner required")
        if role not in INVITABLE.get(actor_role,()):
            raise PermissionError("Only the owner can invite with this role")
        if db.execute(
            """SELECT 1 FROM memberships m JOIN users u ON u.id=m.user_id
               WHERE m.tenant_id=? AND u.email=?""",
            (tenant_id,email),
        ).fetchone():
            raise ValueError("Account is already a member")
        db.execute(
            """INSERT INTO team_invitations(tenant_id,email,token_hash,expires_at,role,invited_by) VALUES (?,?,?,?,?,?)
               ON CONFLICT(tenant_id,email) DO UPDATE SET
               token_hash=excluded.token_hash,expires_at=excluded.expires_at,role=excluded.role,invited_by=excluded.invited_by""",
            (tenant_id,email,digest(code),expires_at,role,owner_id),
        )
        _record_team_event(db,tenant_id,owner_id,email,"invitation_issued",None,role)
    return {"code":code,"expires_at":expires_at,"role":role}


def invitation_seconds():
    try:
        return max(3600,int(float(os.environ.get("AADHI_INVITATION_DAYS","7"))*86400))
    except ValueError:
        return 7*86400


def peek_invitation(code):
    """Public details of an invitation, so the invite link can show who invited whom (no secrets)."""
    with connection() as db:
        row=db.execute(
            """SELECT i.email,i.role,i.expires_at,t.name AS organization FROM team_invitations i JOIN tenants t ON t.id=i.tenant_id
               WHERE i.token_hash=? AND i.expires_at>?""",(digest(code.strip()),int(time.time()))).fetchone()
        if not row:
            raise LookupError("Invitation is invalid or expired")
        has_account=bool(db.execute("SELECT 1 FROM users WHERE email=?",(row["email"],)).fetchone())
    return {**dict(row),"has_account":has_account}


def accept_invitation(user_id, code):
    token_hash=digest(code.strip())
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        invitation=db.execute(
            """SELECT i.tenant_id,i.email,i.role FROM team_invitations i JOIN users u ON u.email=i.email
               WHERE u.id=? AND i.token_hash=? AND i.expires_at>?""",
            (user_id,token_hash,int(time.time())),
        ).fetchone()
        if not invitation:
            raise LookupError("Invitation is invalid or expired")
        tenant_id=invitation["tenant_id"]
        role=invitation["role"] if invitation["role"] in ROLES and invitation["role"]!="owner" else "member"
        db.execute(
            """INSERT INTO memberships(tenant_id,user_id,role) VALUES (?,?,?)
               ON CONFLICT(tenant_id,user_id) DO NOTHING""",
            (tenant_id,user_id,role),
        )
        # The code reached this mailbox, so the address is proven.
        db.execute("UPDATE users SET email_verified_at=?,email_verified_method='invite' WHERE id=? AND email_verified_at IS NULL",(int(time.time()),user_id))
        db.execute("DELETE FROM team_invitations WHERE token_hash=?",(token_hash,))
        _record_team_event(db,tenant_id,user_id,invitation["email"],"invitation_accepted",None,role)
    return {"tenant_id":tenant_id}


def list_invitations(owner_id, tenant_id):
    with connection() as db:
        if not can(require_membership(db,owner_id,tenant_id),"invite"):
            raise PermissionError("Organization owner required")
        rows=db.execute(
            """SELECT email,expires_at,COALESCE(role,'member') AS role FROM team_invitations
               WHERE tenant_id=? AND expires_at>? ORDER BY expires_at,email""",
            (tenant_id,int(time.time())),
        )
        return [dict(row) for row in rows]


def revoke_invitation(owner_id, tenant_id, email):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        actor_role=require_membership(db,owner_id,tenant_id)
        if not can(actor_role,"invite"):
            raise PermissionError("Organization owner required")
        email=email.strip().lower()
        pending=db.execute("SELECT role FROM team_invitations WHERE tenant_id=? AND email=?",(tenant_id,email)).fetchone()
        if pending and (pending["role"] or "member") not in INVITABLE.get(actor_role,()):
            raise PermissionError("Only the owner can revoke this invitation")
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
