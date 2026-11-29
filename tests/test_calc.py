# -*- coding: utf-8 -*-
"""Laskennan testit: varmistetaan Ym-oppaan (SFS-EN ISO 6946) kaavat.

Ajetaan: python3 test_calc.py
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import calc


def simple(name, **kw):
    return dict(id=name, name=name, kind='simple', **kw)


def comp(name, layers, rsi=None, rse=None):
    """layers: [(layer_no, child, share), ...]"""
    return dict(id=name, name=name, kind='composite', rsi=rsi, rse=rse,
                components=[{'layer': l, 'share': s, 'child': c} for l, c, s in layers])


def approx(a, b, tol=1e-3):
    assert a is not None and abs(a - b) < tol, f"odotettiin {b}, saatiin {a}"


# 1) Sarjarakenne: tuulensuoja 25mm/0.055 + lastulevy 13mm/0.23, Rsi=0.13 Rse=0.04
#    R = 0.13 + 0.025/0.055 + 0.013/0.23 + 0.04 = 0.681067 -> U = 1.468284
d = calc.compute(comp('seina', [
    (1, simple('tuulensuoja', lambda_=0.055, thickness_mm=25), 1),
    (2, simple('lastulevy', lambda_=0.23, thickness_mm=13), 1),
]))
approx(d['u_value'], 1.468284)
approx(d['r_total'], 0.681067)
assert d['ratio'] is not None and abs(d['ratio'] - 1.0) < 1e-9  # ei rinnakkaisia -> yhtäsuuret

# 2) Suora U-arvo
d = calc.compute(simple('ikkuna', u_direct=1.3))
approx(d['u_value'], 1.3)

# 3) ODS-esimerkki 1: Nykyinen ulkoseinä (Rse=0.03, Rsi=0.14 kuten taulukossa)
#    K erros2: villa 0.8 (0.045, 95mm) rinnakkain runkotolppa 0.2 (0.14, 95mm)
villa = simple('villa', lambda_=0.045, thickness_mm=95)
tolppa = simple('tolppa', lambda_=0.14, thickness_mm=95)
d = calc.compute(comp('ulkoseina', [
    (1, simple('tuulensuoja', lambda_=0.055, thickness_mm=25), 1),
    (2, villa, 0.8),
    (2, tolppa, 0.2),
    (3, simple('lastulevy', lambda_=0.23, thickness_mm=13), 1),
], rsi=0.14, rse=0.03))
# Käden lasku (Ym-opas kaavat 2-7):
#   R''T = 0.681067 + 1/(0.8/2.111111 + 0.2/0.678571) = 2.165442
#   R'T  = 1/(0.8/2.792178 + 0.2/1.359639)           = 2.306210
#   RT   = 2.235826 -> U = 0.447262
approx(d['u_value'], 0.447262)
approx(d['r_lower'], 2.165442)
approx(d['r_upper'], 2.306210)
approx(d['ratio'], 1.065006)
assert not d['warnings'], d['warnings']

# 4) ODS-esimerkki 2: villa 250 mm
d = calc.compute(comp('ulkoseina250', [
    (1, simple('tuulensuoja', lambda_=0.055, thickness_mm=25), 1),
    (2, simple('villa250', lambda_=0.045, thickness_mm=250), 0.8),
    (2, simple('tolppa250', lambda_=0.14, thickness_mm=250), 0.2),
    (3, simple('lastulevy', lambda_=0.23, thickness_mm=13), 1),
], rsi=0.14, rse=0.03))
approx(d['u_value'], 0.213585)
approx(d['ratio'], 1.041268)

# 5) VIP-esimerkki: eri paksuudet kerroksessa -> varoitus, lasketaan täydellä paksuudella
d = calc.compute(comp('ulkoseina_vip', [
    (1, simple('tuulensuoja', lambda_=0.055, thickness_mm=25), 1),
    (2, simple('vip', lambda_=0.007, thickness_mm=50), 0.8),
    (2, simple('tolppa', lambda_=0.14, thickness_mm=95), 0.2),
    (3, simple('lastulevy', lambda_=0.23, thickness_mm=13), 1),
], rsi=0.14, rse=0.03))
approx(d['u_value'], 0.279716)
assert any('paksuudet eroavat' in w for w in d['warnings']), d['warnings']

# 6) Hintasäännöt
d = calc.compute(simple('a', price_kpl=250, m2_kpl=1.5, price_m2=999))
approx(d['price_m2'], 250 / 1.5)      # e/kpl ÷ m²/kpl; kpl-kentät voittavat
d = calc.compute(simple('b', price_m2=42.5))
approx(d['price_m2'], 42.5)
d = calc.compute(simple('c', price_kpl=250))
assert d['price_m2'] is None and d['warnings']  # toinen kentistä puuttuu

# 7) Yhdistelmän hinta: osuus * osamateriaalin hinta/m2 (käyttäjän sääntö)
d = calc.compute(comp('kate', [
    (1, simple('villa', price_m2=20), 0.8),
    (1, simple('tolppa', price_m2=10), 0.2),
    (2, simple('levy', price_m2=5), 1),
]))
approx(d['price_m2'], 0.8*20 + 0.2*10 + 5)

# 8) Kerros sisäkkäin: yhdistelmä yhdessä kerroksessa
inner = comp('inner', [
    (1, simple('a', lambda_=0.04, thickness_mm=100), 1),
    (2, simple('b', lambda_=0.2, thickness_mm=10), 1),
])
outer = comp('outer', [
    (1, inner, 0.6),
    (1, simple('c', lambda_=0.05, thickness_mm=110), 0.4),
])
d = calc.compute(outer)
# lohko A: R=0.1/0.04+0.01/0.2=2.550 ; lohko B: 0.11/0.05=2.2
# R''T = 0.13 + 1/(0.6/2.55+0.4/2.2) + 0.04 = 2.567432
# R'T  = 1/(0.6/2.72 + 0.4/2.37)            = 2.568292
# RT   = (2.567432+2.568292)/2 = 2.567862 -> U = 0.389429
approx(d['u_value'], 1/2.567862)

# 9) Osuuksien summa != 1 -> varoitus
d = calc.compute(comp('x', [
    (1, simple('a', lambda_=0.04, thickness_mm=100), 0.6),
    (1, simple('b', lambda_=0.2, thickness_mm=100), 0.2),
]))
assert any('osuuksien summa' in w for w in d['warnings'])

# 10) Tyhjä yhdistelmä -> varoitus, ei kaatumista
d = calc.compute(comp('tyhja', []))
assert d['u_value'] is None and d['warnings']

# 11) VIP-käytäntö: sisäkkäinen yhdistelmä rinnakkaisessa kerroksessa
#     kerros2: (VIP 50mm + villa 45mm sarjassa) 0,8  |  tolppa 95mm 0,2
vip_seka = comp('VIP+villa', [
    (1, simple('vip', lambda_=0.007, thickness_mm=50), 1),
    (2, simple('villa45', lambda_=0.045, thickness_mm=45), 1),
])
d = calc.compute(comp('ulkoseina_vip2', [
    (1, simple('tuulensuoja', lambda_=0.055, thickness_mm=25), 1),
    (2, vip_seka, 0.8),
    (2, simple('tolppa', lambda_=0.14, thickness_mm=95), 0.2),
    (3, simple('lastulevy', lambda_=0.23, thickness_mm=13), 1),
], rsi=0.14, rse=0.03))
# lohko A: 0.05/0.007 + 0.045/0.045 = 8.142857 ; lohko B: 0.678571
# R''T = 0.681067 + 1/(0.8/8.142857 + 0.2/0.678571) = 3.225707
# R'T  = 1/(0.8/8.823924 + 0.2/1.359639)            = 4.205918
# RT   = 3.715813 -> U = 0.26912 ; ei paksuusheteroita -> ei varoitusta
approx(d['u_value'], 0.269120)
assert not d['warnings'], d['warnings']

# 12) Pinnat: seinä + ikkuna (ala vähenee, U ppainotettu)
def mat_node(name, u, price):
    m = {'id': name, 'name': name, 'kind': 'simple'}
    m['derived'] = {'u_value': u, 'price_m2': price, 'warnings': []}
    return m

seina = {'id': 's1', 'name': 'Seinä', 'material': mat_node('m1', 0.5, 20.0),
         'sizes': [{'x': 8.0, 'y': 2.7, 'kpl': 1}],
         'parts': [{'sign': 1, 'child': {
             'id': 'i1', 'name': 'Ikkuna', 'material': mat_node('m2', 1.0, 150.0),
             'sizes': [{'x': 1.5, 'y': 1.2, 'kpl': 2}], 'parts': []}}]}
r = calc.compute_surface(seina)
approx(r['area'], 21.6)
approx(r['material_area'], 18.0)
approx(r['loss'], 18.0*0.5 + 3.6*1.0)          # 12.6
approx(r['u'], 12.6/21.6)
approx(r['cost'], 18.0*20.0 + 3.6*150.0)        # 900
assert not r['warnings'], r['warnings']

# 13) Kokoava talo + versio: +talo -vanha_ikkuna +uusi_ikkuna
talo = {'id': 't1', 'name': 'Talo', 'material': None, 'sizes': [],
        'parts': [{'sign': 1, 'child': seina}]}
rt = calc.compute_surface(talo)
approx(rt['area'], 21.6); approx(rt['u'], 12.6/21.6)

vanha_ikk = {'id': 'iv', 'name': 'vanha', 'material': mat_node('m2', 1.0, 150.0),
             'sizes': [{'x': 1.5, 'y': 1.2, 'kpl': 2}], 'parts': []}
uusi_ikk = {'id': 'in', 'name': 'uusi', 'material': mat_node('m3', 0.8, 250.0),
            'sizes': [{'x': 1.5, 'y': 1.2, 'kpl': 2}], 'parts': []}
versio = {'id': 'v1', 'name': 'Versio', 'material': None, 'sizes': [],
          'parts': [{'sign': 1, 'child': talo},
                    {'sign': -1, 'child': vanha_ikk},
                    {'sign': 1, 'child': uusi_ikk}]}
rv = calc.compute_surface(versio)
approx(rv['area'], 21.6)                        # -3.6 +3.6 -> ennallaan
approx(rv['loss'], 12.6 - 3.6*1.0 + 3.6*0.8)
approx(rv['u'], (12.6 - 3.6 + 2.88)/21.6)
approx(rv['cost'], (18*20+3.6*150) - 3.6*150 + 3.6*250)

# 14) Laite-"pinta": 1 m2, hinta 4500 EUR/m2, U = 0
laite = {'id': 'l1', 'name': 'Maalampokone', 'material': mat_node('m4', 0.0, 4500.0),
         'sizes': [{'x': 1.0, 'y': 1.0, 'kpl': 1}], 'parts': []}
vertailu = {'id': 'v2', 'name': 'Vertailu', 'material': None, 'sizes': [],
            'parts': [{'sign': 1, 'child': versio}, {'sign': 1, 'child': laite}]}
rl = calc.compute_surface(vertailu)
approx(rl['area'], 22.6)
approx(rl['cost'], rv['cost'] + 4500.0)
approx(rl['loss'], rv['loss'])                  # U=0 -> ei lisaa hukkaa

print('Kaikki testit OK')
