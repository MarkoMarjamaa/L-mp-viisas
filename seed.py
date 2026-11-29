# -*- coding: utf-8 -*-
"""Siemendata: Materiaalit.ods-esimerkin mukaiset materiaalit.

Ajetaan: python3 seed.py   (tyhjentää ja rakentaa kannan alusta)
"""
import os
import uuid

import db

PATH = db.DB_PATH
if os.path.exists(PATH):
    os.remove(PATH)
conn = db.get_conn()


def mat(name, kind='simple', **kw):
    mid = str(uuid.uuid4())
    conn.execute(
        """INSERT INTO material (id, name, kind, price_m2, price_kpl, m2_kpl,
                                 u_direct, lambda_, thickness_mm, rsi, rse, notes)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (mid, name, kind, kw.get('price_m2'), kw.get('price_kpl'), kw.get('m2_kpl'),
         kw.get('u_direct'), kw.get('lambda_'), kw.get('thickness_mm'),
         kw.get('rsi'), kw.get('rse'), kw.get('notes')))
    return mid


def comp(parent, child, layer=1, share=1.0, pos=0):
    conn.execute(
        "INSERT INTO component (parent_id, child_id, layer, share, position) VALUES (?,?,?,?,?)",
        (parent, child, layer, share, pos))


# --- perusmateriaalit (ODS: W/mK ja paksuus mm) ---
tuulensuoja = mat('Tuulensuojalevy', lambda_=0.055, thickness_mm=25)
villa95 = mat('Eristevilla 95 mm', lambda_=0.045, thickness_mm=95)
villa250 = mat('Eristevilla 250 mm', lambda_=0.045, thickness_mm=250)
tolppa95 = mat('Runkotolppa 95 mm', lambda_=0.14, thickness_mm=95)
tolppa250 = mat('Runkotolppa 250 mm', lambda_=0.14, thickness_mm=250)
vip50 = mat('Tyhjiöeristelevy VIP 50 mm', lambda_=0.007, thickness_mm=50)
lastulevy = mat('Lastulevy 13 mm', lambda_=0.23, thickness_mm=13)

# --- yhdistelmät (ODS: kerrokset; Rse=0,03 / Rsi=0,14 kuten taulukossa) ---
seina_nyky = mat('Nykyinen ulkoseinä', kind='composite', rsi=0.14, rse=0.03)
comp(seina_nyky, tuulensuoja, 1, 1.0)
comp(seina_nyky, villa95, 2, 0.8)
comp(seina_nyky, tolppa95, 2, 0.2)
comp(seina_nyky, lastulevy, 3, 1.0)

seina_250 = mat('Ulkoseinä, villavahvuus nostettu 25 cm:iin', kind='composite', rsi=0.14, rse=0.03)
comp(seina_250, tuulensuoja, 1, 1.0)
comp(seina_250, villa250, 2, 0.8)
comp(seina_250, tolppa250, 2, 0.2)
comp(seina_250, lastulevy, 3, 1.0)

seina_vip = mat('Ulkoseinä, tyhjiöeristelevy (VIP)', kind='composite', rsi=0.14, rse=0.03)
comp(seina_vip, tuulensuoja, 1, 1.0)
comp(seina_vip, vip50, 2, 0.8)
comp(seina_vip, tolppa95, 2, 0.2)   # ODS:n muk. eri paksuus -> sovellus varoittaa
comp(seina_vip, lastulevy, 3, 1.0)

# --- suorat U-arvot (ODS:n alaosan luettelot) ---
mat('Ulkoseinä, tiiliverhoilu', u_direct=0.64)
mat('Katto', u_direct=0.41)
mat('Lattia', u_direct=0.40)
mat('Ikkuna', u_direct=2.7)
mat('Ikkuna 2x (S2k4-12 Argon)', u_direct=2.7)
mat('Ikkuna 2x, selektiivi', u_direct=1.3,
    price_kpl=250.0, m2_kpl=1.5, notes='Esimerkkihinta: 250 €/kpl, 1,5 m²/kpl -> 166,67 €/m²')
mat('Ikkuna 2x, selektiivi, isompi ilmarako', u_direct=1.1)

conn.commit()

import calc  # noqa: E402
print(f"Kanta {PATH} versio {db.get_current_version(conn)}, "
      f"{conn.execute('SELECT COUNT(*) FROM material').fetchone()[0]} materiaalia")
for name, mid in [('Nykyinen ulkoseinä', seina_nyky),
                  ('Ulkoseinä 25 cm', seina_250),
                  ('Ulkoseinä VIP', seina_vip)]:
    row = conn.execute("SELECT * FROM material WHERE id=?", (mid,)).fetchone()
    m = dict(row)
    comps = conn.execute(
        """SELECT c.layer, c.share, m2.* FROM component c
           JOIN material m2 ON m2.id=c.child_id WHERE c.parent_id=? ORDER BY c.layer""",
        (mid,)).fetchall()
    m['components'] = [{'layer': c['layer'], 'share': c['share'], 'child': dict(c)}
                       for c in comps]
    d = calc.compute(m)
    print(f"{name}: U={d['u_value']:.4f} R={d['r_total']:.4f} "
          f"(R'={d['r_upper']:.4f} R''={d['r_lower']:.4f} ratio={d['ratio']:.3f}) "
          f"warn={d['warnings']}")
conn.close()
