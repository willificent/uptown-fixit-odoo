#!/usr/bin/env python3
"""Google People/Gmail client for the uptownfixitchicago business account.

Independent of ~/.config/gws (personal account). Token: ~/.config/gws-business/token.json

Used by the client-intake workflow: find-or-create a Google Contact, keep it in a
per-service-line label group, and cross-link to the Twenty CRM person record.
"""
import json
import os
import re
import time

import requests

TOKEN_PATH = os.path.expanduser("~/.config/gws-business/token.json")
PEOPLE = "https://people.googleapis.com/v1"
DIRECTORY = "https://people.googleapis.com/v1/contactGroups"
PERSON_FIELDS = "names,phoneNumbers,emailAddresses,organizations,externalIds,memberships,addresses"


class AuthError(RuntimeError):
    pass


class GoogleBusiness:
    def __init__(self, token_path=TOKEN_PATH):
        self.token_path = token_path
        if not os.path.exists(token_path):
            raise AuthError(f"no token at {token_path} — run oauth_login.py first")
        with open(token_path) as f:
            self.tok = json.load(f)
        self._refresh_if_stale()

    # ---------- auth ----------
    def _refresh_if_stale(self):
        if self.tok.get("expires_at", 0) > time.time() + 60 and self.tok.get("access_token"):
            return
        r = requests.post("https://oauth2.googleapis.com/token", data={
            "client_id": self.tok["client_id"],
            "client_secret": self.tok["client_secret"],
            "refresh_token": self.tok["refresh_token"],
            "grant_type": "refresh_token",
        }, timeout=30)
        if r.status_code != 200:
            raise AuthError(f"refresh failed {r.status_code}: {r.text[:200]}")
        d = r.json()
        self.tok["access_token"] = d["access_token"]
        self.tok["expires_at"] = int(time.time()) + int(d.get("expires_in", 3600))
        tmp = self.token_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.tok, f, indent=2)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.token_path)

    @property
    def h(self):
        return {"Authorization": f"Bearer {self.tok['access_token']}",
                "Content-Type": "application/json"}

    def _req(self, method, url, **kw):
        r = requests.request(method, url, headers=self.h, timeout=30, **kw)
        if r.status_code == 401:
            self.tok["expires_at"] = 0
            self._refresh_if_stale()
            r = requests.request(method, url, headers=self.h, timeout=30, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {url} -> {r.status_code}: {r.text[:400]}")
        return r.json() if r.content else {}

    # ---------- groups (labels) ----------
    def groups(self):
        out, page = [], None
        while True:
            params = {"groupFields": "name,memberCount", "pageSize": 200}
            if page:
                params["pageToken"] = page
            d = self._req("GET", DIRECTORY, params=params)
            out += d.get("contactGroups", [])
            page = d.get("nextPageToken")
            if not page:
                return out

    def ensure_group(self, name):
        for g in self.groups():
            if g.get("name", "").strip().lower() == name.strip().lower():
                return g["resourceName"]
        d = self._req("POST", DIRECTORY, json={"contactGroup": {"name": name}})
        return d["resourceName"]

    # ---------- contacts ----------
    def connections(self):
        """Every contact in the account, paginated. Authoritative and index-free.
        searchContacts lags behind writes (a contact created seconds ago is not
        returned), so dedupe must never depend on it."""
        out, page = [], None
        while True:
            params = {"personFields": PERSON_FIELDS, "pageSize": 1000}
            if page:
                params["pageToken"] = page
            d = self._req("GET", f"{PEOPLE}/people/me/connections", params=params)
            out += d.get("connections", [])
            page = d.get("nextPageToken")
            if not page:
                return out

    def search(self, query):
        """Raw searchContacts. Index-backed — lag-prone, use for humans, not dedupe."""
        d = self._req("GET", f"{PEOPLE}/people:searchContacts",
                      params={"query": query, "readMask": PERSON_FIELDS, "pageSize": 10})
        return [x.get("person", {}) for x in d.get("results", [])]

    def find(self, phone=None, email=None, name=None):
        """Return the existing contact matching these details, or None.
        Matches normalised phone first, then email, then exact display name."""
        want_phone = normalize_phone(phone) if phone else None
        want_email = (email or "").strip().lower()
        want_name = (name or "").strip().lower()
        for p in self.connections():
            if want_phone:
                for ph in p.get("phoneNumbers", []):
                    if normalize_phone(ph.get("value", "")) == want_phone:
                        return p
            if want_email:
                for e in p.get("emailAddresses", []):
                    if (e.get("value") or "").strip().lower() == want_email:
                        return p
            if want_name:
                for n in p.get("names", []):
                    if (n.get("displayName") or "").strip().lower() == want_name:
                        return p
        return None

    def create(self, *, given, family, phone=None, email=None, org=None,
               group=None, external_id=None, notes=None):
        body = {"names": [{"givenName": given, "familyName": family}]}
        if phone:
            body["phoneNumbers"] = [{"value": normalize_phone(phone), "type": "mobile"}]
        if email:
            body["emailAddresses"] = [{"value": email}]
        if org:
            body["organizations"] = [{"name": org, "type": "work"}]
        if external_id:
            body["externalIds"] = [{"value": external_id, "type": "TWENTY"}]
        if notes:
            body["biographies"] = [{"value": notes, "contentType": "TEXT_PLAIN"}]
        if group:
            body["memberships"] = [{"contactGroupMembership": {"contactGroupResourceName": group}}]
        d = self._req("POST", f"{PEOPLE}/people:createContact",
                      params={"personFields": PERSON_FIELDS}, json=body)
        return d

    def update(self, resource_name, body, update_person_fields):
        return self._req("PATCH", f"{PEOPLE}/{resource_name}:updateContact",
                         params={"updatePersonFields": update_person_fields,
                                 "personFields": PERSON_FIELDS}, json=body)

    def add_to_group(self, group_resource, person_resource):
        return self._req("POST", f"https://people.googleapis.com/v1/{group_resource}/members:modify",
                         json={"resourceNamesToAdd": [person_resource]})

    def gmail_profile(self):
        return self._req("GET", "https://gmail.googleapis.com/gmail/v1/users/me/profile")


def normalize_phone(raw):
    """Best-effort E.164 for US numbers; leaves anything unparseable as digits."""
    if not raw:
        return ""
    d = re.sub(r"[^\d+]", "", str(raw))
    if d.startswith("+"):
        return d
    if len(d) == 10:
        return "+1" + d
    if len(d) == 11 and d.startswith("1"):
        return "+" + d
    return d


def split_name(full_name):
    parts = [p for p in re.split(r"\s+", full_name.strip()) if p]
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0], ""
    return parts[0], " ".join(parts[1:])


if __name__ == "__main__":
    import sys
    g = GoogleBusiness()
    prof = g.gmail_profile()
    print("gmail:", prof.get("emailAddress"))
    print("groups:", [(x.get("name"), x.get("memberCount")) for x in g.groups()][:10])
    if len(sys.argv) > 1 and sys.argv[1] == "--find":
        print(json.dumps(g.find(phone=sys.argv[2]) if len(sys.argv) > 2 else None, indent=2)[:800])
