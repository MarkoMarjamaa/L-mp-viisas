# -*- coding: utf-8 -*-
"""Lämpöviisas — verkossa toimiva sovellus.

Vaihe 1: Materiaalit-välilehti (REST API + staattinen UI).
"""

import uuid

from flask import Flask, jsonify, request, send_from_directory

import calc
import db

app = Flask(__name__, static_folder='static', static_url_path='/static')

MATERIAL_FIELDS = ('name', 'kind', 'price_m2', 'price_kpl', 'm2_kpl',
                   'u_direct', 'lambda_', 'thickness_mm', 'rsi', 'rse', 'notes')


# ---------- apufunktiot ----------

def row_to_material(conn, row, depth=0, path=()):
    """Rivitaulu -> dict; jos composite, liitetään osamateriaalit puuksi."""
    m = dict(row)
    if m['kind'] == 'composite' and depth < 20:
        comps = conn.execute(
            """SELECT c.id AS comp_id, c.layer, c.share, c.position, m.*
               FROM component c JOIN material m ON m.id = c.child_id
               WHERE c.parent_id = ?
               ORDER BY c.layer, c.position, c.id""", (m['id'],)).fetchall()
        m['components'] = []
        for c in comps:
            child_path = path + (m['id'],)
            if c['id'] in child_path:
                continue  # sykahti: jätetään huomioimatta
            child = row_to_material(conn, c, depth + 1, child_path)
            m['components'].append({
                'comp_id': c['comp_id'], 'layer': c['layer'], 'share': c['share'],
                'position': c['position'], 'child': child,
            })
    # lasketaan tämän solmun kokonaisarvot (hinta/m2, U, R) myös alimateriaaleille
    try:
        m['derived'] = calc.compute(m)
    except ValueError as e:
        m['derived'] = {'warnings': [str(e)]}
    return m


def get_material(conn, mid):
    row = conn.execute("SELECT * FROM material WHERE id = ?", (mid,)).fetchone()
    if not row:
        return None
    return row_to_material(conn, row)


def with_derived(m):
    m = dict(m)
    try:
        m['derived'] = calc.compute(m)
    except ValueError as e:
        m['derived'] = {'warnings': [str(e)]}
    return m


def descendants(conn, mid):
    """Kaikki välilliset alimateriaalit (syklien esto)."""
    out = set()
    frontier = [mid]
    while frontier:
        rows = conn.execute(
            f"SELECT child_id FROM component WHERE parent_id IN ({','.join('?'*len(frontier))})",
            frontier).fetchall()
        frontier = [r['child_id'] for r in rows if r['child_id'] not in out]
        out.update(frontier)
    return out


# ---------- API ----------

@app.get('/api/materials')
def list_materials():
    conn = db.get_conn()
    out = []
    for row in conn.execute("SELECT * FROM material ORDER BY name COLLATE NOCASE"):
        m = row_to_material(conn, row)
        d = with_derived(m)
        out.append({
            'id': m['id'], 'name': m['name'], 'kind': m['kind'],
            'n_components': len(m.get('components') or []),
            'price_m2': d['derived'].get('price_m2'),
            'u_value': d['derived'].get('u_value'),
            'r_total': d['derived'].get('r_total'),
            'ratio': d['derived'].get('ratio'),
            'warnings': len(d['derived'].get('warnings') or []),
        })
    conn.close()
    return jsonify(out)


@app.get('/api/materials/<mid>')
def get_one(mid):
    conn = db.get_conn()
    m = get_material(conn, mid)
    conn.close()
    if not m:
        return jsonify({'error': 'ei löytynyt'}), 404
    return jsonify(with_derived(m))


@app.post('/api/materials')
def create_material():
    data = request.get_json(force=True)
    name = (data.get('name') or '').strip()
    if not name:
        return jsonify({'error': 'nimi puuttuu'}), 400
    kind = data.get('kind', 'simple')
    if kind not in ('simple', 'composite'):
        return jsonify({'error': 'virheellinen tyyppi'}), 400
    conn = db.get_conn()
    mid = str(uuid.uuid4())
    conn.execute(
        """INSERT INTO material (id, name, kind, price_m2, price_kpl, m2_kpl,
                                 u_direct, lambda_, thickness_mm, rsi, rse, notes)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (mid, name, kind,
         data.get('price_m2'), data.get('price_kpl'), data.get('m2_kpl'),
         data.get('u_direct'), data.get('lambda_'), data.get('thickness_mm'),
         data.get('rsi'), data.get('rse'), data.get('notes')))
    conn.commit()
    m = get_material(conn, mid)
    conn.close()
    return jsonify(with_derived(m)), 201


@app.put('/api/materials/<mid>')
def update_material(mid):
    data = request.get_json(force=True)
    conn = db.get_conn()
    row = conn.execute("SELECT * FROM material WHERE id = ?", (mid,)).fetchone()
    if not row:
        conn.close()
        return jsonify({'error': 'ei löytynyt'}), 404
    updates, values = [], []
    for f in MATERIAL_FIELDS:
        if f in data:
            updates.append(f"{f} = ?")
            values.append(data[f])
    if not updates:
        conn.close()
        return jsonify({'error': 'ei päivitettäviä kenttiä'}), 400
    values.append(mid)
    conn.execute(
        f"UPDATE material SET {', '.join(updates)}, updated_at = datetime('now') WHERE id = ?",
        values)
    conn.commit()
    m = get_material(conn, mid)
    conn.close()
    return jsonify(with_derived(m))


def _delete_recursive(conn, mid, cascade):
    """Poista materiaali; cascade=1 -> myös *sen* lapset, jos niitä ei enää käytetä."""
    children = ([c['child_id'] for c in conn.execute(
        "SELECT child_id FROM component WHERE parent_id=?", (mid,))]
        if cascade else [])
    conn.execute("DELETE FROM material WHERE id = ?", (mid,))  # component rivit KAARUVAT
    for cid in children:
        used = conn.execute(
            "SELECT 1 FROM component WHERE child_id = ? LIMIT 1", (cid,)).fetchone()
        if not used:
            _delete_recursive(conn, cid, True)


@app.delete('/api/materials/<mid>')
def delete_material(mid):
    cascade = request.args.get('cascade') in ('1', 'true', 'yes')
    conn = db.get_conn()
    used = conn.execute(
        """SELECT m.name FROM component c JOIN material m ON m.id = c.parent_id
           WHERE c.child_id = ?""", (mid,)).fetchall()
    if used:
        names = ', '.join(r['name'] for r in used)
        conn.close()
        return jsonify({'error': f"materiaalia käytetään yhdistelmissä: {names}"}), 409
    used_by_surface = conn.execute(
        """SELECT name FROM surface WHERE material_id = ?""", (mid,)).fetchall()
    if used_by_surface:
        names = ', '.join(r['name'] for r in used_by_surface)
        conn.close()
        return jsonify({'error': f"materiaalia käytetään pinnoilla: {names}"}), 409
    _delete_recursive(conn, mid, cascade)
    conn.commit()
    conn.close()
    return jsonify({'ok': True})


@app.post('/api/materials/<mid>/copy')
def copy_material(mid):
    """Syväkopio: myös kaikki osamateriaalit kopioituvat uusina."""
    conn = db.get_conn()
    m = get_material(conn, mid)
    if not m:
        conn.close()
        return jsonify({'error': 'ei löytynyt'}), 404

    def do_copy(node, suffix):
        new_id = str(uuid.uuid4())
        conn.execute(
            """INSERT INTO material (id, name, kind, price_m2, price_kpl, m2_kpl,
                                     u_direct, lambda_, thickness_mm, rsi, rse, notes)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (new_id, node['name'] + suffix, node['kind'], node['price_m2'],
             node['price_kpl'], node['m2_kpl'], node['u_direct'], node['lambda_'],
             node['thickness_mm'], node['rsi'], node['rse'], node['notes']))
        for c in node.get('components') or []:
            child_new = do_copy(c['child'], '')
            conn.execute(
                "INSERT INTO component (parent_id, child_id, layer, share, position) VALUES (?,?,?,?,?)",
                (new_id, child_new, c['layer'], c['share'], c['position']))
        return new_id

    new_id = do_copy(m, ' (kopio)')
    conn.commit()
    out = get_material(conn, new_id)
    conn.close()
    return jsonify(with_derived(out)), 201


@app.post('/api/materials/<mid>/convert')
def convert_to_composite(mid):
    """Muuntaa yksinkertaisen materiaalin osamateriaaleja sisältäväksi.

    Jos materiaalilla on W/mK + paksuus tai suora U tai hinta, siitä tehdään
    ensimmäiseksi osamateriaaliksi samaa niminen '<nimi> (osa)' -materiaali.
    """
    conn = db.get_conn()
    row = conn.execute("SELECT * FROM material WHERE id = ?", (mid,)).fetchone()
    if not row:
        conn.close()
        return jsonify({'error': 'ei löytynyt'}), 404
    if row['kind'] == 'composite':
        conn.close()
        return jsonify({'error': 'on jo osamateriaaleja sisältävä'}), 400

    has_data = any(row[f] is not None for f in
                   ('u_direct', 'lambda_', 'thickness_mm', 'price_m2', 'price_kpl', 'm2_kpl'))
    if has_data:
        part_id = str(uuid.uuid4())
        conn.execute(
            """INSERT INTO material (id, name, kind, price_m2, price_kpl, m2_kpl,
                                     u_direct, lambda_, thickness_mm, notes)
               VALUES (?,?, 'simple', ?,?,?,?,?,?,?)""",
            (part_id, row['name'] + ' (osa)', row['price_m2'], row['price_kpl'],
             row['m2_kpl'], row['u_direct'], row['lambda_'], row['thickness_mm'],
             row['notes']))
        conn.execute(
            "INSERT INTO component (parent_id, child_id, layer, share, position) VALUES (?,? ,1,1,0)",
            (mid, part_id))

    conn.execute(
        """UPDATE material SET kind='composite', price_m2=NULL, price_kpl=NULL, m2_kpl=NULL,
                               u_direct=NULL, lambda_=NULL, thickness_mm=NULL,
                               updated_at=datetime('now')
           WHERE id=?""", (mid,))
    conn.commit()
    m = get_material(conn, mid)
    conn.close()
    return jsonify(with_derived(m))


@app.post('/api/materials/<mid>/components')
def add_component(mid):
    data = request.get_json(force=True)
    child_id = data.get('child_id')
    conn = db.get_conn()
    if not conn.execute("SELECT 1 FROM material WHERE id=?", (child_id,)).fetchone():
        conn.close()
        return jsonify({'error': 'osamateriaalia ei löydy'}), 400
    if not conn.execute("SELECT 1 FROM material WHERE id=?", (mid,)).fetchone():
        conn.close()
        return jsonify({'error': 'ei löytynyt'}), 404
    if child_id == mid or mid in descendants(conn, child_id):
        conn.close()
        return jsonify({'error': 'syntyisi viitesykli'}), 400
    layer = int(data.get('layer', 1))
    share = float(data.get('share', 1.0))
    pos = conn.execute(
        "SELECT COALESCE(MAX(position)+1, 0) FROM component WHERE parent_id=? AND layer=?",
        (mid, layer)).fetchone()[0]
    conn.execute(
        "INSERT INTO component (parent_id, child_id, layer, share, position) VALUES (?,?,?,?,?)",
        (mid, child_id, layer, share, pos))
    conn.commit()
    m = get_material(conn, mid)
    conn.close()
    return jsonify(with_derived(m)), 201


@app.put('/api/components/<int:comp_id>')
def update_component(comp_id):
    data = request.get_json(force=True)
    conn = db.get_conn()
    comp = conn.execute("SELECT * FROM component WHERE id=?", (comp_id,)).fetchone()
    if not comp:
        conn.close()
        return jsonify({'error': 'ei löytynyt'}), 404
    layer = int(data.get('layer', comp['layer']))
    share = float(data.get('share', comp['share']))
    if (layer != comp['layer'] or share != comp['share']):
        conn.execute("UPDATE component SET layer=?, share=? WHERE id=?", (layer, share, comp_id))
        conn.commit()
    m = get_material(conn, comp['parent_id'])
    conn.close()
    return jsonify(with_derived(m))


@app.delete('/api/components/<int:comp_id>')
def delete_component(comp_id):
    conn = db.get_conn()
    comp = conn.execute("SELECT * FROM component WHERE id=?", (comp_id,)).fetchone()
    if not comp:
        conn.close()
        return jsonify({'error': 'ei löytynyt'}), 404
    conn.execute("DELETE FROM component WHERE id=?", (comp_id,))
    conn.commit()
    m = get_material(conn, comp['parent_id'])
    conn.close()
    return jsonify(with_derived(m))


# ---------- pinnat / asunnot ----------

def surface_tree(conn, sid, depth=0, path=()):
    row = conn.execute("SELECT * FROM surface WHERE id = ?", (sid,)).fetchone()
    if not row:
        return None
    s = dict(row)
    s['sizes'] = [dict(r) for r in conn.execute(
        "SELECT id, x, y, kpl FROM surface_size WHERE surface_id = ? ORDER BY id",
        (sid,))]
    s['material'] = None
    if s['material_id']:
        mrow = conn.execute("SELECT * FROM material WHERE id = ?",
                            (s['material_id'],)).fetchone()
        if mrow:
            s['material'] = row_to_material(conn, mrow)
    s['parts'] = []
    if depth < 15:
        rows = conn.execute(
            """SELECT sp.id AS part_id, sp.sign, sp.position, s2.*
               FROM surface_part sp JOIN surface s2 ON s2.id = sp.child_id
               WHERE sp.parent_id = ?
               ORDER BY sp.position, sp.id""", (sid,)).fetchall()
        for p in rows:
            if p['id'] in path + (sid,):
                continue  # kierto: ohitetaan
            child = surface_tree(conn, p['id'], depth + 1, path + (sid,))
            if child:
                s['parts'].append({'part_id': p['part_id'], 'sign': p['sign'],
                                   'position': p['position'], 'child': child})
    s['calc'] = calc.compute_surface(s)
    return s


def surface_descendants(conn, sid):
    out = set()
    frontier = [sid]
    while frontier:
        rows = conn.execute(
            f"SELECT child_id FROM surface_part WHERE parent_id IN "
            f"({','.join('?' * len(frontier))})", frontier).fetchall()
        frontier = [r['child_id'] for r in rows if r['child_id'] not in out]
        out.update(frontier)
    return out


@app.get('/api/surfaces')
def list_surfaces():
    conn = db.get_conn()
    rows = conn.execute("SELECT id FROM surface ORDER BY name COLLATE NOCASE").fetchall()
    out = [surface_tree(conn, r['id']) for r in rows]
    conn.close()
    return jsonify([s for s in out if s])


@app.post('/api/surfaces')
def create_surface():
    data = request.get_json(force=True)
    name = (data.get('name') or '').strip()
    if not name:
        return jsonify({'error': 'nimi puuttuu'}), 400
    mid = data.get('material_id') or None
    if mid and not db.get_conn().execute(
            "SELECT 1 FROM material WHERE id=?", (mid,)).fetchone():
        return jsonify({'error': 'materiaalia ei ole olemassa'}), 400
    sid = str(uuid.uuid4())
    conn = db.get_conn()
    conn.execute("INSERT INTO surface (id, name, material_id, notes) VALUES (?,?,?,?)",
                 (sid, name, mid, data.get('notes')))
    conn.commit()
    s = surface_tree(conn, sid)
    conn.close()
    return jsonify(s), 201


@app.get('/api/surfaces/<sid>')
def get_surface(sid):
    conn = db.get_conn()
    s = surface_tree(conn, sid)
    conn.close()
    if not s:
        return jsonify({'error': 'ei löytynyt'}), 404
    return jsonify(s)


@app.put('/api/surfaces/<sid>')
def update_surface(sid):
    data = request.get_json(force=True)
    conn = db.get_conn()
    if not conn.execute("SELECT 1 FROM surface WHERE id=?", (sid,)).fetchone():
        conn.close()
        return jsonify({'error': 'ei löytynyt'}), 404
    fields, vals = [], []
    for f in ('name', 'material_id', 'notes'):
        if f in data:
            fields.append(f"{f} = ?")
            vals.append(data[f] or None)
    if fields:
        vals.append(sid)
        conn.execute(f"UPDATE surface SET {', '.join(fields)} WHERE id = ?", vals)
        conn.commit()
    s = surface_tree(conn, sid)
    conn.close()
    return jsonify(s)


def _delete_surface_recursive(conn, sid, cascade):
    children = ([p['child_id'] for p in conn.execute(
        "SELECT child_id FROM surface_part WHERE parent_id=?", (sid,))]
        if cascade else [])
    conn.execute("DELETE FROM surface WHERE id = ?", (sid,))
    for cid in children:
        used = conn.execute(
            "SELECT 1 FROM surface_part WHERE child_id = ? LIMIT 1", (cid,)).fetchone()
        if not used:
            _delete_surface_recursive(conn, cid, True)


@app.delete('/api/surfaces/<sid>')
def delete_surface(sid):
    cascade = request.args.get('cascade') in ('1', 'true', 'yes')
    conn = db.get_conn()
    used = conn.execute(
        """SELECT s.name FROM surface_part sp JOIN surface s ON s.id = sp.parent_id
           WHERE sp.child_id = ?""", (sid,)).fetchall()
    if used:
        names = ', '.join(r['name'] for r in used)
        conn.close()
        return jsonify({'error': f" pintaa käytetään pinnalla: {names}"}), 409
    _delete_surface_recursive(conn, sid, cascade)
    conn.commit()
    conn.close()
    return jsonify({'ok': True})


@app.post('/api/surfaces/<sid>/copy')
def copy_surface(sid):
    """Syväkopio: myös alapinnat kopioituvat itsenäisiksi (uudet nimet + (kopio))."""
    conn = db.get_conn()
    s = surface_tree(conn, sid)
    if not s:
        conn.close()
        return jsonify({'error': 'ei löytynyt'}), 404

    def do_copy(node):
        new_id = str(uuid.uuid4())
        conn.execute("INSERT INTO surface (id, name, material_id, notes) VALUES (?,?,?,?)",
                     (new_id, node['name'] + ' (kopio)', node['material_id'],
                      node.get('notes')))
        for z in node.get('sizes') or []:
            conn.execute("INSERT INTO surface_size (surface_id, x, y, kpl) VALUES (?,?,?,?)",
                         (new_id, z['x'], z['y'], z['kpl']))
        for pos, p in enumerate(node.get('parts') or []):
            child_new = do_copy(p['child'])
            conn.execute(
                "INSERT INTO surface_part (parent_id, child_id, sign, position) "
                "VALUES (?,?,?,?)", (new_id, child_new, p['sign'], pos))
        return new_id

    new_id = do_copy(s)
    conn.commit()
    out = surface_tree(conn, new_id)
    conn.close()
    return jsonify(out), 201


@app.post('/api/surfaces/<sid>/sizes')
def add_surface_size(sid):
    d = request.get_json(force=True)
    try:
        x, y = float(d['x']), float(d['y'])
    except (KeyError, TypeError, ValueError):
        return jsonify({'error': 'x ja y vaaditaan numeroina'}), 400
    kpl = int(d.get('kpl') or 1)
    conn = db.get_conn()
    if not conn.execute("SELECT 1 FROM surface WHERE id=?", (sid,)).fetchone():
        conn.close()
        return jsonify({'error': 'ei löytynyt'}), 404
    conn.execute("INSERT INTO surface_size (surface_id, x, y, kpl) VALUES (?,?,?,?)",
                 (sid, x, y, max(1, kpl)))
    conn.commit()
    s = surface_tree(conn, sid)
    conn.close()
    return jsonify(s)


@app.put('/api/surfaces/<sid>/sizes/<int:zid>')
def update_surface_size(sid, zid):
    d = request.get_json(force=True)
    conn = db.get_conn()
    row = conn.execute("SELECT * FROM surface_size WHERE id=? AND surface_id=?",
                       (zid, sid)).fetchone()
    if not row:
        conn.close()
        return jsonify({'error': 'kokoriviä ei löytynyt'}), 404
    x = float(d.get('x', row['x']))
    y = float(d.get('y', row['y']))
    kpl = int(d.get('kpl', row['kpl']) or 1)
    conn.execute("UPDATE surface_size SET x=?, y=?, kpl=? WHERE id=?",
                 (x, y, max(1, kpl), zid))
    conn.commit()
    s = surface_tree(conn, sid)
    conn.close()
    return jsonify(s)


@app.delete('/api/surfaces/<sid>/sizes/<int:zid>')
def delete_surface_size(sid, zid):
    conn = db.get_conn()
    conn.execute("DELETE FROM surface_size WHERE id=? AND surface_id=?", (zid, sid))
    conn.commit()
    s = surface_tree(conn, sid)
    conn.close()
    return jsonify(s)


@app.post('/api/surfaces/<sid>/parts')
def add_surface_part(sid):
    d = request.get_json(force=True)
    child_id = d.get('child_id')
    sign = -1 if int(d.get('sign', 1) or 1) < 0 else 1
    conn = db.get_conn()
    if not conn.execute("SELECT 1 FROM surface WHERE id=?", (sid,)).fetchone():
        conn.close()
        return jsonify({'error': 'ei löytynyt'}), 404
    if not conn.execute("SELECT 1 FROM surface WHERE id=?", (child_id,)).fetchone():
        conn.close()
        return jsonify({'error': 'alapintaa ei ole olemassa'}), 404
    if sid == child_id or sid in surface_descendants(conn, child_id):
        conn.close()
        return jsonify({'error': 'kierto: valittu pinta sisältää tämän pinnan'}), 409
    pos = conn.execute("SELECT COALESCE(MAX(position),0)+1 FROM surface_part "
                       "WHERE parent_id=?", (sid,)).fetchone()[0]
    conn.execute("INSERT INTO surface_part (parent_id, child_id, sign, position) "
                 "VALUES (?,?,?,?)", (sid, child_id, sign, pos))
    conn.commit()
    s = surface_tree(conn, sid)
    conn.close()
    return jsonify(s)


@app.put('/api/surfaces/<sid>/parts/<int:pid>')
def update_surface_part(sid, pid):
    d = request.get_json(force=True)
    conn = db.get_conn()
    row = conn.execute("SELECT * FROM surface_part WHERE id=? AND parent_id=?",
                       (pid, sid)).fetchone()
    if not row:
        conn.close()
        return jsonify({'error': 'osaviitettä ei löytynyt'}), 404
    sign = row['sign']
    if 'sign' in d:
        sign = -1 if int(d['sign'] or 1) < 0 else 1
    conn.execute("UPDATE surface_part SET sign=? WHERE id=?", (sign, pid))
    conn.commit()
    s = surface_tree(conn, sid)
    conn.close()
    return jsonify(s)


@app.delete('/api/surfaces/<sid>/parts/<int:pid>')
def delete_surface_part(sid, pid):
    conn = db.get_conn()
    conn.execute("DELETE FROM surface_part WHERE id=? AND parent_id=?", (pid, sid))
    conn.commit()
    s = surface_tree(conn, sid)
    conn.close()
    return jsonify(s)


# ---------- kustannusrivit ----------

def _cost_row_out(conn, row):
    s = surface_tree(conn, row['surface_id'])
    out = dict(row)
    out['surface_name'] = s['name'] if s else '(poistettu)'
    out['surface_calc'] = s['calc'] if s else {}
    out['calc'] = calc.compute_cost_row(out['surface_calc'], row['keskiarvo_k'],
                                        row['cop'], row['c_kwh'])
    return out


@app.get('/api/cost_rows')
def list_cost_rows():
    conn = db.get_conn()
    rows = conn.execute(
        "SELECT * FROM cost_row ORDER BY position, id").fetchall()
    out = [_cost_row_out(conn, r) for r in rows]
    conn.close()
    return jsonify(out)


@app.post('/api/cost_rows')
def create_cost_row():
    d = request.get_json(force=True)
    sid = d.get('surface_id')
    conn = db.get_conn()
    if not conn.execute("SELECT 1 FROM surface WHERE id=?", (sid,)).fetchone():
        conn.close()
        return jsonify({'error': 'valitse olemassa oleva pinta'}), 400
    pos = conn.execute("SELECT COALESCE(MAX(position),0)+1 FROM cost_row").fetchone()[0]
    cur = conn.execute(
        "INSERT INTO cost_row (surface_id, keskiarvo_k, cop, c_kwh, position) "
        "VALUES (?,?,?,?,?)",
        (sid, float(d.get('keskiarvo_k') or 0), float(d.get('cop') or 1),
         float(d.get('c_kwh') or 0), pos))
    conn.commit()
    row = conn.execute("SELECT * FROM cost_row WHERE id=?",
                       (cur.lastrowid,)).fetchone()
    out = _cost_row_out(conn, row)
    conn.close()
    return jsonify(out), 201


@app.put('/api/cost_rows/<int:rid>')
def update_cost_row(rid):
    d = request.get_json(force=True)
    conn = db.get_conn()
    row = conn.execute("SELECT * FROM cost_row WHERE id=?", (rid,)).fetchone()
    if not row:
        conn.close()
        return jsonify({'error': 'riviä ei löytynyt'}), 404
    vals = {f: row[f] for f in ('surface_id', 'keskiarvo_k', 'cop', 'c_kwh')}
    for f in ('surface_id', 'keskiarvo_k', 'cop', 'c_kwh'):
        if f in d:
            if f == 'surface_id':
                if not conn.execute("SELECT 1 FROM surface WHERE id=?",
                                    (d[f],)).fetchone():
                    conn.close()
                    return jsonify({'error': 'pintaa ei ole olemassa'}), 400
                vals[f] = d[f]
            else:
                vals[f] = float(d[f] or 0)
    conn.execute(
        "UPDATE cost_row SET surface_id=?, keskiarvo_k=?, cop=?, c_kwh=? WHERE id=?",
        (vals['surface_id'], vals['keskiarvo_k'], vals['cop'], vals['c_kwh'], rid))
    conn.commit()
    out = _cost_row_out(conn, conn.execute("SELECT * FROM cost_row WHERE id=?",
                                           (rid,)).fetchone())
    conn.close()
    return jsonify(out)


@app.delete('/api/cost_rows/<int:rid>')
def delete_cost_row(rid):
    conn = db.get_conn()
    conn.execute("DELETE FROM cost_row WHERE id=?", (rid,))
    conn.commit()
    conn.close()
    return jsonify({'ok': True})


@app.get('/')
def index():
    return send_from_directory(app.static_folder, 'index.html')


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=False)
