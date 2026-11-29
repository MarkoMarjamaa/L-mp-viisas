# -*- coding: utf-8 -*-
"""Lämmönläpäisykertoimen ja hintojen laskenta.

Noudattaa julkaisua "Energiatehokkuus – Rakennusosien lämmönläpäisykertoimen
laskenta" (ym.fi, 12.3.2025), joka perustuu SFS-EN ISO 6946:2017 -standardiin.

Säännöt lyhyesti:
- Peräkkäiset (sarjaa olevat) kerrokset: RT = Rsi + R1 + R2 + ... + Rn + Rse   (kaava 3)
- Yksittäisen ainekerroksen lämmönvastus: R = d / λU                            (kaava 2)
- RINNAKKAISET osuudet samassa kerroksessa: lasketaan
  * ylälikiarvo R'T: koko rakenne jaetaan lämpövirran suuntaisiin lohkoihin,
    kunkin lohkon kokonaisvastus lasketaan ja yhdistetään kaavalla 5
    1/R'T = f_a/RT_a + f_b/RT_b + ...
  * alalikiarvo R''T: kerros kerrallaan rinnakkaiset lohkot yhdistetään kaavalla 6
    1/R_j'' = f_a/R_ja + f_b/R_jb + ...
  * lopullinen RT on näiden keskiarvo: RT = (R'T + R''T)/2                       (kaava 4)
  * U = 1/RT                                                                     (kaava 1)
- Jos R'T / R''T > 1,5, tällä menetelmällä ei saa luotettavaa tulosta
  (tarkempi laskenta tai viivamaisten kylmäsiltojen korjaustermi ΔUΨ tarvitaan).

ODS-esimerkkitaulukon kaava (osuudella painotettujen R-arvojen summa rinnakkaisille
kerroksille) EI ole standardin mukainen: se vastaa tilannetta, jossa osuudet olisivat
peräkkäin eivätkä rinnakkain, ja aliarvioi U-arvoa (esim. nykyinen ulkoseinä:
taulukko 0,40 vs. standardin mukainen 0,447 W/m2K).
"""

EPS = 1e-9

DEFAULT_RSI = 0.13  # vaakasuora lämpövirta (taulukko 2)
DEFAULT_RSE = 0.04

# Sisäiset rakenteet:
#   ('leaf', R, depth_mm)         yksittäinen lehti (R = d/λ tai 1/U)
#   ('seq', [layer, ...])         peräkkäiset kerrokset
#   ('layer', [(share, branch)])  yksi kerros: yksi tai useampi rinnakkainen haara


def _is_pure_leaf_branch(branch):
    """True jos haara on tyyppiä seq[yksikerros[yksi lehti]]."""
    return (branch[0] == 'seq' and len(branch[1]) == 1
            and branch[1][0][0] == 'layer' and len(branch[1][0][1]) == 1
            and branch[1][0][1][0][1][0] == 'leaf')


def _unwrap_leaf(branch):
    return branch[1][0][1][0][1]


def _branch_depth(branch):
    """Rinnakkaisen haaran paksuus mm (None jos tuntematon)."""
    if branch[0] == 'leaf':
        return branch[2]
    total = 0.0
    for layer in branch[1]:
        brs = layer[1]
        if len(brs) == 1:
            d = _branch_depth(brs[0][1])
        else:
            ds = [_branch_depth(b) for _, b in brs]
            if any(d is None for d in ds):
                return None
            d = min(ds)
        if d is None:
            return None
        total += d
    return total


def _seq_blocks(seq):
    """Tuottaa (osuus, R_polku) -parit kaikille koko rakenteen läpi kulkeville lohkoille."""
    acc = [(1.0, 0.0)]
    for layer in seq:
        nxt = []
        for f_acc, r_acc in acc:
            for share, branch in layer[1]:
                if branch[0] == 'leaf':
                    nxt.append((f_acc * share, r_acc + branch[1]))
                else:
                    for f_b, r_b in _seq_blocks(branch[1]):
                        nxt.append((f_acc * share * f_b, r_acc + r_b))
        acc = nxt
    return acc


def _r_upper(seq, rsi, rse):
    """Ylälikiarvo R'T (kaava 5, pintavastukset mukana)."""
    total = 0.0
    for f, r in _seq_blocks(seq):
        rt = rsi + r + rse
        if rt > EPS and rt != float('inf'):
            total += f / rt
    return 1.0 / total if total > EPS else float('inf')


def _r_lower(seq):
    """Alalikiarvo R''T ilman pintavastuksia (kaavat 6-7)."""
    total = 0.0
    for layer in seq:
        branches = layer[1]
        if len(branches) == 1:
            br = branches[0][1]
            total += br[1] if br[0] == 'leaf' else _r_lower(br[1])
        else:
            s = 0.0
            for share, br in branches:
                r = br[1] if br[0] == 'leaf' else _r_lower(br[1])
                if r != float('inf') and r > EPS:
                    s += share / r
            total += 1.0 / s if s > EPS else float('inf')
    return total


def _leaf_r(node, warnings):
    """Yksinkertaisen materiaalin lämmönvastus R ja paksuus mm."""
    lam, d_mm, u_dir = node.get('lambda_'), node.get('thickness_mm'), node.get('u_direct')
    if lam and d_mm:
        return (d_mm / 1000.0) / lam, float(d_mm)
    if u_dir:
        return 1.0 / u_dir, None
    warnings.append(f"Materiaalilta '{node.get('name')}' puuttuu U-arvo tai W/mK + paksuus")
    return float('inf'), None


def _to_seq(node, warnings, path=()):
    """Muuntaa materiapuurakenteen sisäiseksi kerrossekvenssiksi.

    kerros = ('layer', [(osuus, haara), ...]); useampi haara = rinnakkaiset.
    """
    mid = node.get('id')
    if mid in path:
        raise ValueError(f"Sykli materiaaliviitteessä: {node.get('name')}")
    path = path + ((mid,) if mid else ())

    if node.get('kind', 'simple') == 'simple':
        r, depth = _leaf_r(node, warnings)
        return ('seq', [('layer', [(1.0, ('leaf', r, depth))])])

    comps = node.get('components') or []
    layers = {}
    for c in comps:
        layers.setdefault(c.get('layer', 1), []).append(c)
    out_layers = []
    for layer_no in sorted(layers):
        entries = sorted(layers[layer_no], key=lambda c: c.get('position', 0))
        branches = []
        for c in entries:
            share = c.get('share')
            share = 1.0 if share is None else float(share)
            branches.append((share, _to_seq(c['child'], warnings, path)))
        if len(branches) == 1:
            # yksittäinen osamateriaali: sulauta sen kerrokset osaksi isäntää
            br = branches[0][1]
            out_layers.extend(br[1] if br[0] == 'seq' else [('layer', [(1.0, br)])])
            continue
        # rinnakkaiset haarat: tarkista paksuuksien yhdenmukaisuus
        ds = [_branch_depth(b) for _, b in branches]
        known = [d for d in ds if d is not None]
        if known and (len(ds) != len(known) or max(known) - min(known) > 0.01):
            warnings.append(
                f"Kerroksen {layer_no} rinnakkaisten haarojen paksuudet eroavat "
                f"({', '.join(f'{d:.0f} mm' if d else '?' for d in ds)}). "
                "Lisää paksuusero omaksi kerroksekseen (esim. tuuletettu rakonosa); "
                "nyt kunkin haaran R lasketaan täyden paksuuden mukaan.")
        out_layers.append(('layer', branches))
    if not out_layers:
        warnings.append(f"Yhdistelmämateriaalilla '{node.get('name')}' ei ole osamateriaaleja")
    return ('seq', out_layers)


def compute_price(node, warnings=None, path=()):
    """Lasketaan hinta €/m2 käyttäjän säännön mukaisesti.

    - Yksinkertainen: jos hinta/kpl TAI m2/kpl on syötetty, hinta/m2 = tulo
      (molemmat vaaditaan tuloon); muuten suora hinta/m2.
    - Yhdistelmä: summa(osuus * osamateriaalin hinta/m2).
    """
    if warnings is None:
        warnings = []
    mid = node.get('id')
    if mid in path:
        raise ValueError("Sykli materiaaliviitteessä")
    path = path + ((mid,) if mid else ())

    if node.get('kind', 'simple') == 'simple':
        p_kpl, m2_kpl = node.get('price_kpl'), node.get('m2_kpl')
        if p_kpl is not None or m2_kpl is not None:
            if p_kpl is not None and m2_kpl is not None:
                return p_kpl / m2_kpl
            warnings.append(
                f"Materiaalilta '{node.get('name')}' puuttuu toinen kentistä "
                "hinta/kpl ja m2/kpl — hinta/m2 ei laskettavissa")
            return None
        return node.get('price_m2')

    total, has = 0.0, False
    for c in node.get('components') or []:
        p = compute_price(c['child'], warnings, path)
        if p is not None:
            total += (c.get('share') if c.get('share') is not None else 1.0) * p
            has = True
    return total if has else None


def compute(node):
    """Laskee materiaalin kokonaisarvot.

    Palauttaa dict: price_m2, u_value, r_total, r_upper, r_lower, ratio, warnings.
    """
    warnings = []
    price = compute_price(node, warnings)

    if node.get('kind', 'simple') == 'simple':
        r, _depth = _leaf_r(node, warnings)
        u = (1.0 / r) if r not in (0.0, float('inf')) else None
        return {
            'price_m2': price, 'u_value': u, 'r_total': r if r != float('inf') else None,
            'r_upper': None, 'r_lower': None, 'ratio': None, 'warnings': warnings,
        }

    seq = _to_seq(node, warnings)
    if not seq[1]:
        return {'price_m2': price, 'u_value': None, 'r_total': None,
                'r_upper': None, 'r_lower': None, 'ratio': None, 'warnings': warnings}
    rsi = node.get('rsi') if node.get('rsi') is not None else DEFAULT_RSI
    rse = node.get('rse') if node.get('rse') is not None else DEFAULT_RSE

    # osuuuksien summat kerroksittain
    layer_no = 0
    for layer in seq[1]:
        if len(layer[1]) > 1:
            layer_no += 1
            s = sum(sh for sh, _ in layer[1])
            if abs(s - 1.0) > 0.005:
                warnings.append(
                    f"Rinnakkaisen kerroksen {layer_no} osuuksien summa on {s:.3f} (tulisi olla 1)")

    r_low = _r_lower(seq[1]) + rsi + rse
    r_up = _r_upper(seq[1], rsi, rse)
    if r_low == float('inf') or r_up == float('inf'):
        return {'price_m2': price, 'u_value': None, 'r_total': None,
                'r_upper': None, 'r_lower': None, 'ratio': None, 'warnings': warnings}
    ratio = r_up / r_low if r_low > EPS else None
    if ratio and ratio > 1.5:
        warnings.append(
            f"Ylä-/alalikiarvojen suhde {ratio:.2f} > 1,5: menetelmä ei tuota luotettavaa "
            "tulosta, tarvitaan tarkempi laskenta (ISO 6946 / 2D)")
    r_t = (r_up + r_low) / 2.0
    return {
        'price_m2': price,
        'u_value': 1.0 / r_t if r_t > EPS else None,
        'r_total': r_t, 'r_upper': r_up, 'r_lower': r_low, 'ratio': ratio,
        'warnings': warnings,
    }


# ---------- pintojen (asunnot) laskenta ----------

def compute_surface(node, _path=()):
    """Laskee pinnan kokonaisarvot.

    node = {
      id, name,
      material: materiaalisolmu incl. derived (tai None = kokoava pinta,
                esim. talo tai versiojuuri),
      sizes: [{x, y, kpl}],          -- omat koot, pinta-ala = Σ x*y*kpl
      parts: [{sign, child}],        -- alapinnat
    }

    Semantiikka:
    * Kerroksen jälkeen siirrytään additiivisiin suureisiin:
      m² × W/m²K = W/K (loss) ja m² × €/m2 = € (cost). Näitä ainoastaan
      summataan/vähennetään pintojen välillä; U = loss/area on vain esitysmuoto.
    * Materiaalipinnan (esim. ulkoseinä) MATERIAALIN alasta vähennetään
      alapintojen (esim. ikkunat) alat; alapinnat tuovat oman W/K:n ja €:n
      omalle alalleen.
    * Kokoavalla pinnalla (ei materiaalia) W/K ja € summataan etumerkkeineen:
      versioiden +/−-lasku (talo − vanha_ikkuna + uusi_ikkuna).
    Palauttaa: area, material_area, loss (Σ U·A), u, cost (Σ A·hinta),
    cost_per_m2, warnings.
    """
    warnings = []
    sid = node.get('id')
    path = _path + ((sid,) if sid else ())
    mat = node.get('material')
    own = sum((s.get('x') or 0) * (s.get('y') or 0) * (s.get('kpl') or 1)
              for s in (node.get('sizes') or []))

    recs = []
    for p in (node.get('parts') or []):
        ch = p['child']
        if ch.get('id') in path:
            warnings.append(f"Alapinta '{ch.get('name')}' aiheuttaisi kierron, ohitettu")
            continue
        recs.append((p.get('sign', 1), compute_surface(ch, path)))

    if mat:
        d = mat.get('derived') or {}
        u_mat = d.get('u_value')
        p_mat = d.get('price_m2') or 0.0
        if u_mat is None:
            warnings.append(f"Materiaalilta '{mat.get('name')}' puuttuu U-arvo, "
                            "laskettu arvolla 0")
        child_area = sum(c['area'] for _s, c in recs)
        mat_area = own - child_area
        if mat_area < -1e-9:
            warnings.append("Alapintojen yhteispinta-ala ylittää pääpinnan alan")
            mat_area = 0.0
        area = mat_area + child_area
        loss = mat_area * (u_mat or 0.0) + sum(c['loss'] for _s, c in recs)
        cost = mat_area * p_mat + sum(c['cost'] for _s, c in recs)
    else:
        if own > 0:
            warnings.append("Kokoavalla pinnalla on omia kokoja: ala lisätään "
                            "ilman U-arvoa ja hintaa (niin kuin 0-U-laite)")
        area = own + sum(sgn * c['area'] for sgn, c in recs)
        loss = sum(sgn * c['loss'] for sgn, c in recs)
        cost = sum(sgn * c['cost'] for sgn, c in recs)

    for _s, c in recs:
        warnings.extend(c['warnings'])
    if area < -1e-9:
        warnings.append("Nettopinta-ala on negatiivinen")
    u = loss / area if area > 1e-9 else None
    return {
        'area': area,
        'material_area': (mat_area if mat else 0.0),
        'loss': loss,
        'u': u,
        'cost': cost,
        'cost_per_m2': cost / area if area > 1e-9 else None,
        'warnings': warnings,
    }


# ---------- kustannusrivien laskenta ----------

HOURS_A = 8760.0  # h/a


def compute_cost_row(surface_calc, keskiarvo_k, cop, c_kwh):
    """Lämpöhukka W = Keskiarvo K × W/K; lämmityslämpö W = /COP;
    vuosikulutus kWh/a = W × 8760/1000; vuosihinta €/a = kWh/a × c/kWh / 100
    (sisääntulo c/kWh, tulos €/a)."""
    warnings = []
    wk = surface_calc.get('loss') or 0.0          # W/K
    k = keskiarvo_k or 0.0
    c = cop if cop and cop > 0 else None
    if cop is not None and cop <= 0:
        warnings.append("COP ≤ 0: lämmityslämpöä ei voi laskea")
    hinta_w = k * wk                              # W (lämpöhukka)
    lampo_w = hinta_w / c if c else None          # W (lämmityslämpö)
    kwh_a = lampo_w * HOURS_A / 1000.0 if lampo_w is not None else None
    # c/kWh → €/a: kerroin 1/100
    eur_a = kwh_a * (c_kwh or 0.0) / 100.0 if kwh_a is not None else None
    return {
        'w_k': wk,
        'hint_w': hinta_w,
        'lampo_w': lampo_w,
        'kwh_a': kwh_a,
        'eur_a': eur_a,
        'material_cost_e': surface_calc.get('cost'),
        'warnings': warnings,
    }
