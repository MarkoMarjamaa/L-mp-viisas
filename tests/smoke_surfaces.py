# -*- coding: 'utf-8' -*-
"""Pintojen (Asunnot) API-savutesti. Vaatii käynnissä olevan palvelimen."""
import json
import urllib.request
import urllib.error

BASE = 'http://localhost:5000/api'
created = []


def req(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(BASE + path, data=data, method=method,
                               headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(r) as x:
            return x.status, json.load(x)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def approx(a, b, tol=1e-3):
    assert a is not None and abs(a - b) < tol, f'{a} != {b}'


def ok(cond, msg):
    print(('OK   ' if cond else 'VIRI ') + msg)
    assert cond, msg


kanta_ennen = req('GET', '/materials')[1]

# 1) seinäpinta (materiaali Nykyinen ulkoseinä) + koot
mats = {m['name']: m for m in kanta_ennen}
seina_u = mats['Nykyinen ulkoseinä']['u_value']
st, sein = req('POST', '/surfaces', {'name': 'DEMO Ulkoseinä',
                                     'material_id': mats['Nykyinen ulkoseinä']['id']})
created.append(sein['id'])
ok(st == 201, 'seinäpinta luotu')

req('POST', f"/surfaces/{sein['id']}/sizes", {'x': 8, 'y': 2.7, 'kpl': 2})
req('POST', f"/surfaces/{sein['id']}/sizes", {'x': 5, 'y': 2.7, 'kpl': 1})

# 2) ikkunapinta (Ikkuna 2x, selektiivi)
st, ikk = req('POST', '/surfaces', {'name': 'DEMO Ikkunat',
                                    'material_id': mats['Ikkuna 2x, selektiivi']['id']})
created.append(ikk['id'])
req('POST', f"/surfaces/{ikk['id']}/sizes", {'x': 1.5, 'y': 1.2, 'kpl': 4})

# 3) ikkunat kiinni seinään -> ala vähenee materiaalista
st, sein = req('POST', f"/surfaces/{sein['id']}/parts", {'child_id': ikk['id']})
c = sein['calc']
ok(approx(c['area'], 56.7) is None, 'seinäelementin ala 56,7 m²')
approx(c['material_area'], 56.7 - 7.2)
ikk_u = mats['Ikkuna 2x, selektiivi']['u_value']
approx(c['loss'], 49.5 * seina_u + 7.2 * ikk_u)
ok(not c['warnings'], f"ei varoituksia (oli {c['warnings']})")

# 4) talo = kokoava pinta
st, talo = req('POST', '/surfaces', {'name': 'DEMO Talo'})
created.append(talo['id'])
st, talo = req('POST', f"/surfaces/{talo['id']}/parts", {'child_id': sein['id']})
approx(talo['calc']['area'], 56.7)
approx(talo['calc']['u'], c['loss'] / 56.7)

# 5) versio: +talo -vanhat_ikkunat +uudet_ikkunat
st, uusi = req('POST', '/surfaces', {'name': 'DEMO Uudet ikkunat'})
created.append(uusi['id'])
st2, u_ikk_m = req('POST', '/materials', {'name': 'DEMO Ikkuna U3', 'u_direct': 0.8,
                                          'price_m2': 250.0})
req('PUT', f"/surfaces/{uusi['id']}", {'material_id': u_ikk_m['id']})
req('POST', f"/surfaces/{uusi['id']}/sizes", {'x': 1.5, 'y': 1.2, 'kpl': 4})
st, versio = req('POST', '/surfaces', {'name': 'DEMO Talo v2'})
created.append(versio['id'])
req('POST', f"/surfaces/{versio['id']}/parts", {'child_id': talo['id'], 'sign': 1})
req('POST', f"/surfaces/{versio['id']}/parts", {'child_id': ikk['id'], 'sign': -1})
st, versio = req('POST', f"/surfaces/{versio['id']}/parts", {'child_id': uusi['id'], 'sign': 1})
vc = versio['calc']
approx(vc['area'], 56.7)
approx(vc['loss'], c['loss'] - 7.2 * ikk_u + 7.2 * 0.8)
ok(vc['u'] < talo['calc']['u'], 'version U parempi kuin alkuperäisen')

# 6) laite-pinta: 1 m2, 4500 EUR/m2, U=0 -> hinta mukaan, U lähes ennallaan
st, laide = req('POST', '/materials', {'name': 'DEMO Maalämpökone',
                                       'u_direct': 0.0, 'price_m2': 4500.0})
st, laite_p = req('POST', '/surfaces', {'name': 'DEMO Laite', 'material_id': laide['id']})
created.append(laite_p['id'])
req('POST', f"/surfaces/{laite_p['id']}/sizes", {'x': 1, 'y': 1, 'kpl': 1})
st, vertailu = req('POST', '/surfaces', {'name': 'DEMO Vertailu'})
created.append(vertailu['id'])
req('POST', f"/surfaces/{vertailu['id']}/parts", {'child_id': versio['id']})
st, vertailu = req('POST', f"/surfaces/{vertailu['id']}/parts", {'child_id': laite_p['id']})
vt = vertailu['calc']
approx(vt['cost'], vc['cost'] + 4500.0)
approx(vt['loss'], vc['loss'])

# 7) kierto estetty
code, _ = req('POST', f"/surfaces/{ikk['id']}/parts", {'child_id': talo['id']})
ok(code == 409, 'kierto estetty (409)')

# 8) poistorajoitukset
code, _ = req('DELETE', f"/surfaces/{ikk['id']}")
ok(code == 409, 'käytössä olevaa pintaa ei voi poistaa (409)')
code, _ = req('DELETE', f"/materials/{mats['Nykyinen ulkoseinä']['id']}")
ok(code == 409, 'pinnoilla käytettyä materiaalia ei voi poistaa (409)')

# 9) syväkopio itsenäiseksi
st, kopio = req('POST', f"/surfaces/{talo['id']}/copy")
created.append(kopio['id'])
approx(kopio['calc']['u'], talo['calc']['u'])
# muokkaa kopion ikkunapintaa -> alkuperäinen ei muutu
k_ikk = kopio['parts'][0]['child']['parts'][0]['child']['id']
req('PUT', f"/surfaces/{k_ikk}", {'name': 'DEMO kopion ikkuna'})
t2 = req('GET', f"/surfaces/{talo['id']}")[1]
ok(t2['parts'][0]['child']['parts'][0]['child']['name'] == 'DEMO Ikkunat',
   'kopion muokkaus ei koske alkuperäistä')

# 10) siivous ja kuntotarkastus
for sid in created:
    code, _ = req('DELETE', f'/surfaces/{sid}?cascade=1')
for name in ('DEMO Ikkuna U3', 'DEMO Maalämpökone'):
    m = next(x for x in req('GET', '/materials')[1] if x['name'] == name)
    req('DELETE', f"/materials/{m['id']}?cascade=1")
jäljellä = req('GET', '/surfaces')[1]
ok(len(jäljellä) == 0, f'pinnat siivottu (jäljellä {len(jäljellä)})')
ok(len(req('GET', '/materials')[1]) == len(kanta_ennen), 'materiaalit ennallaan')

print('\nPintatestit läpi')
