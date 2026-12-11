#!/usr/bin/env python3
"""Backfill the Google business contact book from Odoo, using a dedicated business Google account.

For every active Odoo client: match an existing Google contact (by odoo:<id> externalId,
then phone, then email, then exact name); fill gaps (address, email, org, service group,
external id); create the card if absent. Idempotent — run with --dry to preview.

Usage:  python3 backfill-from-odoo.py [--dry]
"""
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gpeople import GoogleBusiness, normalize_phone, split_name  # noqa: E402

DRY = '--dry' in sys.argv

SQL = r"""
SELECT p.id, coalesce(p.name,''), coalesce(p.phone,''), coalesce(p.email,''),
       coalesce(p.street,''), coalesce(p.street2,''), coalesce(p.city,''),
       coalesce(p.zip,''), p.is_company, coalesce(pc.name,''),
       coalesce((SELECT string_agg(c.name->>'en_US', ', ')
                 FROM res_partner_res_partner_category_rel r
                 JOIN res_partner_category c ON c.id = r.category_id
                 WHERE r.partner_id = p.id), '')
FROM res_partner p
LEFT JOIN res_partner pc ON pc.id = p.parent_id
WHERE p.active
  AND p.customer_rank > 0
  AND p.is_company = false
  AND p.id NOT IN (SELECT partner_id FROM res_users)
ORDER BY p.id;
"""

raw = subprocess.run(
    ['docker', 'exec', 'odoo-db', 'psql', '-U', 'odoo', '-d', 'odoo', '-tAF', '\x1f', '-c', SQL],
    capture_output=True, text=True, check=True).stdout

rows = []
for line in raw.splitlines():
    if not line.strip():
        continue
    f = line.split('\x1f')
    rows.append({
        'id': int(f[0]), 'name': f[1], 'phone': f[2], 'email': f[3],
        'street': f[4], 'street2': f[5], 'city': f[6], 'zip': f[7],
        'parent': f[9], 'tags': f[10],
    })

TAG_TO_GROUP = {
    'Uptown Fixit': 'Uptown Fixit',
    'Scholar Support Services': 'Scholar Support',
    'IT Support': 'IT Support',
}

g = GoogleBusiness()
groups = {name: g.ensure_group(name) for name in TAG_TO_GROUP.values()}
people = g.connections()


def ext_ids(p):
    return [x.get('value', '') for x in p.get('externalIds', [])]


def match(row):
    want_oid = 'odoo:%d' % row['id']
    for p in people:
        if want_oid in ext_ids(p):
            return p
    if row['phone']:
        w = normalize_phone(row['phone'])
        for p in people:
            for ph in p.get('phoneNumbers', []):
                if normalize_phone(ph.get('value', '')) == w:
                    return p
    if row['email']:
        w = row['email'].strip().lower()
        for p in people:
            for e in p.get('emailAddresses', []):
                if (e.get('value') or '').strip().lower() == w:
                    return p
    for p in people:
        for n in p.get('names', []):
            if (n.get('displayName') or '').strip().lower() == row['name'].strip().lower():
                return p
    return None


def address_block(row):
    if not (row['street'] or row['city']):
        return None
    return {
        'type': 'home',
        'streetAddress': row['street'],
        'extendedAddress': row['street2'],
        'city': row['city'],
        'region': 'IL',
        'postalCode': row['zip'],
        'country': 'United States',
        'countryCode': 'US',
    }


def group_for(row):
    for tag in [t.strip() for t in row['tags'].split(',') if t.strip()]:
        if tag in TAG_TO_GROUP:
            return groups[TAG_TO_GROUP[tag]]
    return None


created, updated, unchanged, failed = [], [], [], []

for row in rows:
    if 'test' in row['name'].lower() or row['email'].endswith('example.invalid'):
        continue
    try:
        p = match(row)
        want_group = group_for(row)
        addr = address_block(row)

        if p is None:
            given, family = split_name(row['name'])
            if not DRY:
                g.create(given=given, family=family,
                         phone=row['phone'] or None, email=row['email'] or None,
                         org=row['parent'] or None, group=want_group,
                         external_id='odoo:%d' % row['id'])
                if addr:
                    # create() has no address field: patch it straight after
                    p2 = g.find(phone=row['phone'] or None, email=row['email'] or None,
                                name=row['name'])
                    if p2:
                        g.update(p2['resourceName'],
                                 {'etag': p2['etag'], 'addresses': [addr]}, 'addresses')
            created.append(row['name'])
            continue

        body, mask = {}, []
        have_addr = bool(p.get('addresses'))
        if addr and not have_addr:
            body['addresses'] = [addr]; mask.append('addresses')
        have_email = any((e.get('value') or '').strip() for e in p.get('emailAddresses', []))
        email_on_other_card = any(
            (e.get('value') or '').strip().lower() == row['email'].strip().lower()
            for q in people if q['resourceName'] != p['resourceName']
            for e in q.get('emailAddresses', []))
        if row['email'] and not have_email and not email_on_other_card:
            body['emailAddresses'] = [{'value': row['email'], 'type': 'home'}]
            mask.append('emailAddresses')
        have_phone = bool(p.get('phoneNumbers'))
        if row['phone'] and not have_phone:
            body['phoneNumbers'] = [{'value': normalize_phone(row['phone']), 'type': 'mobile'}]
            mask.append('phoneNumbers')
        if row['parent'] and not p.get('organizations'):
            body['organizations'] = [{'name': row['parent'], 'type': 'work'}]
            mask.append('organizations')
        if 'odoo:%d' % row['id'] not in ext_ids(p):
            ext = list(ext_ids(p)) + ['odoo:%d' % row['id']]
            body['externalIds'] = [{'value': v, 'type': 'TWENTY'} for v in ext]
            mask.append('externalIds')

        if mask:
            if not DRY:
                body['etag'] = p['etag']
                g.update(p['resourceName'], body, ','.join(mask))
            updated.append((row['name'], ','.join(mask)))
        else:
            unchanged.append(row['name'])

        # group membership is a separate endpoint; ensure it after the card exists
        if want_group:
            have_groups = {m.get('contactGroupMembership', {}).get('contactGroupResourceName')
                           for m in p.get('memberships', [])}
            if want_group not in have_groups:
                if not DRY:
                    g.add_to_group(want_group, p['resourceName'])
                updated.append((row['name'], 'member:' + want_group.split('/')[-1]))
    except Exception as e:  # keep going; report per-contact
        failed.append((row['name'], str(e)[:160]))

print('\nODDO CLIENT ROSTER: %d' % len(rows))
print('\nCREATED (%d):' % len(created))
for n in created:
    print('  +', n)
print('\nUPDATED (%d):' % len(updated))
for n, why in updated:
    print('  ~', n, '->', why)
print('\nUNCHANGED (%d): %s' % (len(unchanged), ', '.join(unchanged)))
if failed:
    print('\nFAILED (%d):' % len(failed))
    for n, e in failed:
        print('  !', n, e)
print('\nDRY RUN — nothing written' if DRY else '\nDONE')
