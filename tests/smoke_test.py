# -*- coding: utf-8 -*-
"""Päästä päähän -savutesti REST-API:lle. Aj: python3 smoke_test.py (palvelin käynnissä)"""
import json
import urllib.request

BASE = 'http://localhost:5000/api'


def req(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(BASE + path, data=data, method=method,
                               headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(r) as resp:
            return resp.status, json.load(resp)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def check(cond, msg):
    print(('OK   ' if cond else 'VIRHE ') + msg)
    assert cond, msg


# 1) hae olemassa oleva yhdistelmä
st, mats = req('GET', '/materials')
seina = next(m for m in mats if m['name'] == 'Nykyinen ulkoseinä')
st, full = req('GET', f"/materials/{seina['id']}")
check(st == 200 and abs(full['derived']['u_value'] - 0.4473) < 0.001,
      f"GET yhdistelmä U={full['derived']['u_value']:.4f}")

# 2) luo uusi yksinkertainen, hinta/kpl + m2/kpl -> hinta/m2 laskettu
st, m = req('POST', '/materials', {'name': 'TEST kipsilevy', 'lambda_': 0.21,
                                   'thickness_mm': 13, 'price_kpl': 30, 'm2_kpl': 3.3})
check(st == 201 and abs(m['derived']['price_m2'] - 30 / 3.3) < 0.01,
      f"POST hinta laskettu {m['derived']['price_m2']} (30/3.3={30/3.3:.2f})")
check(abs(m['derived']['u_value'] - 1000 * 0.21 / 13) < 0.01, 'POST U laskettu λ/d')

# 3) päivitys: tyhjennä kpl-kentät -> suora hinta tulemaan
st, m2 = req('PUT', f"/materials/{m['id']}", {'price_kpl': None, 'm2_kpl': None, 'price_m2': 55})
check(st == 200 and abs(m2['derived']['price_m2'] - 55) < 0.01, 'PUT suora hinta vapautui')

# 4) muunna osamateriaalimateriaaliksi -> vanhat tiedot osaksi
st, m3 = req('POST', f"/materials/{m['id']}/convert")
check(st == 200 and m3['kind'] == 'composite' and len(m3['components']) == 1,
      'convert: composite + 1 osa')
check(m3['components'][0]['child']['lambda_'] == 0.21, 'convert: λ säilyi osalla')
# compositeen kuuluu pintavastukset: U = 1/(0.13 + 0.013/0.21 + 0.04)
check(abs(m3['derived']['u_value'] - 1 / (0.13 + 0.013 / 0.21 + 0.04)) < 0.01,
      f"convert: U periytyi {m3['derived']['u_value']:.3f}")

# 5) lisää osamateriaali toiseen kerrokseen -> kerrokset peräkkäin
st, villa = req('GET', '/materials')
villa = next(x for x in villa if x['name'] == 'Eristevilla 95 mm')
st, m4 = req('POST', f"/materials/{m['id']}/components",
             {'child_id': villa['id'], 'layer': 2, 'share': 1})
check(st == 201 and len(m4['components']) == 2, 'komponentin lisäys')
# U: sarjaa 13mm/0.21 + 95mm/0.045 + pintavastukset 0.13/0.04
rt = 0.13 + 0.013 / 0.21 + 0.095 / 0.045 + 0.04
check(abs(m4['derived']['u_value'] - 1 / rt) < 0.001,
      f"sarjan U {m4['derived']['u_value']:.4f} == {1/rt:.4f}")

# 6) syklien esto: älä anna lisätä isää lapsen sisälle
st, err = req('POST', f"/materials/{villa['id']}/components", {'child_id': m['id'], 'layer': 1})
check(st in (400, 409) and 'sykli' in err.get('error', '').lower(),
      f"sykliehto estyi: {err.get('error')}")

# 7) komponentin muokkaus: siirto samaan kerrokseen -> rinnakkain, osuusvaroitus
comp_id = next(c['comp_id'] for c in m4['components']
               if c['child']['name'].startswith('Eristevilla'))
st, m5 = req('PUT', f"/components/{comp_id}", {'layer': 1, 'share': 0.5})
check(st == 200 and any(c['comp_id'] == comp_id and c['layer'] == 1
                        for c in m5['components']), 'komponentin muokkaus')
check(any('osuuksien summa' in w for w in m5['derived']['warnings']), 'osuusvaroitus näkyy')

# 8) komponentin poisto
st, m6 = req('DELETE', f"/components/{comp_id}")
check(st == 200 and len(m6['components']) == 1, 'komponentin poisto')

# 9) syväkopio: muunnelma, jolla oma kopio osista
st, cp = req('POST', f"/materials/{seina['id']}/copy")
check(cp['name'] == 'Nykyinen ulkoseinä (kopio)' and len(cp['components']) == 4, 'kopio luotu')
osa = cp['components'][1]
st, _ = req('PUT', f"/materials/{osa['child']['id']}", {'thickness_mm': 250})
st, cp2 = req('GET', f"/materials/{cp['id']}")
st, alkup = req('GET', f"/materials/{seina['id']}")
# kopiossa vain villa paksuuntui (tolppa jää 95 mm -> eri paksuudet kerrokseen, varoitus):
# R''T = 0.681067 + 1/(0.8/5.555556 + 0.2/0.678571) = 2.960326
# R'T  = 1/(0.8/6.236623 + 0.2/1.359639)            = 3.631432 -> RT = 3.295879
check(abs(cp2['derived']['u_value'] - 1/3.295879) < 0.001,
      f"kopion muokkaus toimii itsenäisesti U={cp2['derived']['u_value']:.4f}")
check(abs(alkup['derived']['u_value'] - 0.4473) < 0.001, 'alkuperäinen ennallaan')

# 10) poistorajoite: osassa käytetty ei poistu
st, err = req('DELETE', f"/materials/{cp2['components'][0]['child']['id']}")
check(st == 409, f"käytössä olevan poisto estyi: {err.get('error')}")

# 11) siivous (cascade: only-this-composite-children mukaan)
for mid in (cp['id'], m['id']):
    st, _ = req('DELETE', f'/materials/{mid}?cascade=1')
    assert st == 200, mid
st, mats = req('GET', '/materials')
check(not any(x['name'].startswith('TEST') for x in mats), 'siivous OK')
check(len(mats) == 17, f"kanta ennallaan: {len(mats)} materiaalia")

print('\nSavutesti läpi')
