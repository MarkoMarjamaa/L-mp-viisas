# Lämpöviisas — vaihe 0: Mikä, miksi
Tällä ohjelmalla laskin oman taloni lämpöhäviön. Tällä voi myös tehdä yksinkertaisia hintavertailuja milloin jokin kalliimpi paremmin eristävä materiaali maksaa itsensä takaisin. 

Tärkein on silti saatava lämpöhukka/C eli kuinka paljon talosi häviää lämpöenergiaa per lämpötilaero ulkoilmaan. Tein itse lopulliset laskelmat sillä. 
Hain Ilmatieteenlaitokselta lämmitytarveluvun ja käytin sitä. Keskiarvo K on siis lämmitystarveluku päivittäisenä keskiarvona. Se mitä itse tein: käytin omaa mittaria, loin sillä oman lämmitystarvelukufunktion. Ilmatieteenlaitoksen luku käyttää tavoitelämpötilana +17C, koska oletus on että ihmiset tuottavat lopun, jos sisälämpötila +20C. Muutin oman funktion käyttämään +18C, koska se vastasi paremmin kesäkuukausien lämmitystä. Tuo ero voi johtua korkeammasta sisälämpötilasta tai suuremmasta pinta-alasta/asukas. 

Anthropicin Claudelta kysyin sitten arvion ilmanvaihdon osuudesta ja se antoi arvion 150m2 talolle 62W/K. Tein tuolle vielä painovoimaisen ilmanvaihdon korjauksen missä kesällä kerroin on 0,5 ja talvella 1,5. Luvuthan ovat toki aika paljon hatusta vedettyjä, mutta näitä minulla ei ole mahdollisuutta mitata. 

Tämän kaiken kun sitten vein lopulliseen funktioon, jolle olin syöttänyt neljän vuoden ajalta oman lämmitystarvelukuni, niin vastaavus todellisen kulutuksen kanssa olikin jo hyvin lähellä. Etenkin <400kWh/päivässä oli 1:1, sen jälkeen alkoi maalämpökoneen tehokerroin laskea, ja tuolloin pystyin myös tarkemmin arvioimaan miten tehokerroin käyttäytyi talvella. Keskiarvo oli n.3 mutta talvipakkasilla laski arvoon 2. 

Tärkein tässä oli että sain mitatut kulutusarvot liitettyä teoreettisiin laskelmiin talon pintojen U-arvoista, jolloin voi tarpeen mukaan paremmin taloudellisesti perustella korjausten yhteydessä tehtäviä materiaalivalintoja. 

Minulla ei ole tarkoitus antaa minkäänlaista tukea, ts. sinun pitää jo koodista ymmärtää miten tämä asennetaan. Mitään päivityksiäkään tuskin on tulossa. Sain jo omat laskelmani tehtyä. Jätin oman tietokantani mukaan niin näet miten mallinsin talon. 

# Lämpöviisas — vaihe 1: Materiaalit

<img width="2115" height="862" alt="Screenshot from 2026-11-16 23-03-32" src="https://github.com/user-attachments/assets/4724fd64-e33f-4c25-9c75-0a59ec927425" />

Python/Flask-sovellus asunnon pintamateriaalien, U-arvojen ja lämmitysenergian
mallinnukseen. Tämä vaihe sisältää **Materiaalit**-välilehden; Asunnot ja
Laskelmat tulevat myöhemmin.

## Käynnistys

```bash
pip install flask
python3 seed.py        # (valinnainen) esimerkkiaineisto Materiaalit.ods:sta
python3 app.py         # -> http://localhost:5000
```

Kanta `lampoviisas.db` (SQLite) syntyy ja versioituu automaattisesti avauksessa.

## Tietokannan versiointi

Taulu `db_version` pitää yllä tietoa kannan versiosta. Uusi versio = lisää
siirtymäfunktio `db.py`:n `MIGRATIONS`-sanakirjaan (esim. `{2: _v2}`), niin vanhat
kannat päivittyvät automaattisesti.

## Laskentasäännöt

### Hinta €/m²
- Suora syöttö TI TAI hinta/kpl × m²/kpl.
- Jos kumpi tahansa kpl-kentistä on täytetty, Hinta/m² lukitaan (vaaleanharmaa,
  lasketaan). Molemmat vaaditaan tuloon; editoitavuus palautuu tyhjentämällä
  molemmat.
- Yhdistelmä: Σ osuus × osamateriaalin hinta/m².

### U-arvo (Ym "Rakennusosien lämmönläpäisykertoimen laskenta" 12.3.2025 / SFS-EN ISO 6946)
- Yksinkertainen: U = λ/d tai suora syöttö.
- Yhdistelmä: sama kerrosnumero = **rinnakkain**, eri kerrokset = **peräkkäin**.
  - Peräkkäin: RT = Rsi + ΣR + Rse (kaava 3), R = d/λ (kaava 2).
  - Rinnakkain: ylälikiarvo R′T lohko-ohella (kaava 5) ja alalikiarvo R″T
    kerroskohtaisesti (kaava 6), joista RT = (R′T + R″T)/2 (kaava 4).
  - Jos R′T/R″T > 1,5 → varoitus (tarkempi laskenta tarvitaan).
  - Pintavastukset Rsi/Rse muokattavissa (oletus 0,13 / 0,04, vaakasuora).

**Huom. ODS-esimerkin kaavasta:** taulukko painotti rinnakkaisten materiaalien
R-arvot osuuksilla ja laski ne yhteen (kuten peräkkäin), mikä aliarvioi U-arvon:
nykyinen ulkoseinä 0,40 vs. standardin mukainen **0,447 W/m²K** (25 cm: 0,18 vs.
0,214). Sovellus noudattaa standardia; vanha tulos saadaan vertailua varten
kommentoiduista kaavoista.

Jos rinnakkaisten haarojen paksuudet eroavat (VIP-esimerkki: villa 50 mm vs.
tolppa 95 mm), sovellus varoittaa ja laskee haarojen R:t täyden paksuuden mukaan —
paksuusero kannattaa mallintaa omaksi kerroksekseen.

## Kansio

| tiedosto | sisältö |
|---|---|
| `app.py` | Flask-sovellus + REST-API (`/api/materials`, `/api/components`) |
| `db.py`  | SQLite + versioinnu siirtymineen |
| `calc.py` | U-arvo- ja hintalaskenta (ISO 6946 ylä-/alalikiarvo) |
| `seed.py` | Materiaalit.ods-esimerkin aineisto |
| `test_calc.py` | laskennan yksikkötestit (10 kpl) |
| `smoke_test.py` | API-päästä-päähän-testit (palvelin käynnissä) |
| `static/` | selinkäyttöliittymä (välilehdet, lista, editori) |

## Käyttöliittymä

- Lista näyttää kaikki materiaalit kokonaisarvoineen (hinta/m², U, R).
- Rivistä klikkaus tuo editorin alas: perustiedot, hinta-/U-kentät lukituslogiikoineen,
  yksinkertaisen muunnos osamateriaalimateriaaliksi, kerros-/osuustaulu, varoitukset.
- Kopioi tekee syväkopion (myös osamateriaalit omiksi kopioikseen) — pohja
  muunnelmille ja kannattavuuslaskelmille.
- Poisto estyy, jos materiaali on käytössä yhdistelmässä; `cascade=1` siivoaa
  myös käytöstä vapautuneet osat.

## Asunnot (v2)

<img width="2115" height="1025" alt="Screenshot from 2026-11-16 23-04-51" src="https://github.com/user-attachments/assets/84be8c73-80f5-49de-bc24-59af33405f30" />


Pintamalli (`surface`, `surface_size`, `surface_part` — skeemaversio 2):

- **Pinta** = valinnainen materiaali + koot (useita x·y-pari, kpl).
  Pinta-ala = Σ x·y·kpl.
- **Alapinnat** (esim. ikkunat seinässä): materiaalipinnan *materiaalikerroksen*
  ala vähenee alapintojen aloilla; alapinnat tuovat oman U:n ja hinnan omalle
  alalleen → pinta-alapainotettu keskiarvo. Näkyvät arvot: koko elementin ala
  ja erikseen materiaalikerroksen ala.
- **Kokoava pinta** (ilman materiaalia) = talo tai version juuri: alapinnat
  etumerkkeineen (+ lisää / − vähentää).
- **Version teko**: uusi kokoava pinta, osat `+ talo`, `− vanha ikkuna`,
  `+ uusi ikkuna` (sama pinta-ala → Ala ennallaan, U ja hinta muuttuvat).
  Alkuperäisen talon editointi ei sola juoksua, koska diffit elävät mukana.
- **Laite-"pinta"**: 1 m²:n pinta, jonka materiaalin €/m² = laitteen hinta ja
  U = 0 → kustannus mukaan vertailuun, U käytännössä muuttumattomana.
- Pintakohtaiset U-arvot ovat pinta-alapainotettuja keskiarvoja;
  häviö Σ(U·A) on additiivinen → vertailu/kannattavuus lasketaan siitä.
- Pintakiellot: kierto estetty (409), käytössä olevaa pintaa ei poisteta
  (409, `?cascade=1` poistaa orvonat lapset), pinnoilla käytettyä materiaalia
  ei poisteta (409). Syväkopio tekee&pintoineen itsenäisen kopion.

## Kustannukset (v3)

<img width="2115" height="1244" alt="Screenshot from 2026-11-16 23-08-33" src="https://github.com/user-attachments/assets/99ab1e50-3d21-4857-b55b-51953211fa7f" />


`cost_row`-taulu (skeemaversio 3): rivi = pinta + Keskiarvo K + COP + c/kWh.

Kaavat: lämpöhukka W = K × W/K · lämmityslämpö W = lämpöhukka ÷ COP ·
vuosikulutus kWh/a = W × 8760 ÷ 1000 · sähkö €/a = kWh/a × c/kWh ÷ 100
(c/kWh syöte → €/a tulos).
Rivillä näkyvät myös pinnan W/K ja materiaalien kokonaishinta €.
Pinnan poisto poistaa rivit (FK CASCADE).

Rivit valitaan checkboxilla Kustannusvertailu-kaavioon: käyrä = hankintahinta +
vuodet × sähkö €/a; vuosimäärä syötettävissä (oletus 10); SVG skaalautuu käyrien mukaan.
