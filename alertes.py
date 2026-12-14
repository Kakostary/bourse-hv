"""
Bourse de l'HV — World of Warcraft: Forever.

Lancé par GitHub toutes les heures, ce programme :
  1. lit les prix de tous les objets (Alliance + Neutre) chez Umbral Market,
  2. traduit les noms en français (dictionnaire + Wowhead, petit à petit),
  3. prépare les fichiers de l'appli (dossier _site) que GitHub met en ligne,
  4. envoie les alertes Discord (+150 %) et, le soir, le résumé du jour.

Rien n'est stocké en dehors de deux petits fichiers : la mémoire des alertes
et le cache des traductions (qui arrête de grossir une fois tout traduit).
"""
import json
import os
import shutil
import sys
import time
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

# ----------------------- RÉGLAGES -----------------------
REGION = "eu"
TYPES_SERVEUR = ["B"]       # A = JcJ, B = JcE, D = JdR, E = JdR JcJ (on peut en mettre plusieurs)
HOTELS = ["alliance", "neutral"]   # neutral = hôtel des ventes neutre
SEUIL = 2.5                 # 2.5 = +150 % par rapport à la moyenne 7 jours
PRIX_MINI = 100             # ignore les objets à moins de 1 pa (en cuivre)
VENTES_MINI = 1             # alerte seulement si l'objet se vend au moins 1 fois/jour
PAUSE_HEURES = 12           # pas de nouvelle alerte pour le même objet avant 12 h
ALERTES_ARTISANAT_SEULEMENT = True   # les alertes ne concernent que les matériaux d'artisanat
HEURE_RESUME = 20           # résumé quotidien sur Discord à 20 h (heure de Paris)
TRADUCTIONS_PAR_HEURE = 400 # noms traduits via Wowhead à chaque passage
BUTINS_PAR_HEURE = 150      # fiches « Butin de » lues sur Wowhead à chaque passage
MONSTRES_MAX = 10           # nombre de monstres gardés par objet
# --------------------------------------------------------

API = "https://umbralmarket.com/api/forever/v1/"
UA = "BourseHV-Forever/2.0 (appli entre amis, alertes Discord)"
WEBHOOK = os.environ.get("DISCORD_WEBHOOK", "")
ROLE = os.environ.get("DISCORD_ROLE_ID", "").strip()
LIEN_APPLI = os.environ.get("LIEN_APPLI", "")
ETAT = "etat_alertes.json"
CACHE_FR = "traductions.json"
SITE = "_site"
PARIS = ZoneInfo("Europe/Paris")
NOMS_HV = {"alliance": "Alliance", "neutral": "Neutre", "horde": "Horde"}
TAXE = {"alliance": 0.05, "horde": 0.05, "neutral": 0.15}

CLASSES = {
    0: ("Consommables", {0: "Divers", 1: "Potions", 2: "Élixirs", 3: "Flacons", 4: "Parchemins",
                         5: "Nourriture et boissons", 6: "Améliorations", 7: "Bandages", 8: "Autres"}),
    1: ("Sacs", {}),
    2: ("Armes", {0: "Haches 1M", 1: "Haches 2M", 2: "Arcs", 3: "Armes à feu", 4: "Masses 1M", 5: "Masses 2M",
                  6: "Armes d'hast", 7: "Épées 1M", 8: "Épées 2M", 10: "Bâtons", 13: "Armes de pugilat",
                  14: "Divers", 15: "Dagues", 16: "Armes de jet", 18: "Arbalètes", 19: "Baguettes",
                  20: "Cannes à pêche"}),
    3: ("Gemmes", {}),
    4: ("Armures", {0: "Divers", 1: "Tissu", 2: "Cuir", 3: "Mailles", 4: "Plaques", 6: "Boucliers",
                    7: "Librams", 8: "Idoles", 9: "Totems"}),
    5: ("Réactifs", {}),
    6: ("Projectiles", {}),
    7: ("Artisanat", {1: "Pièces", 2: "Explosifs", 3: "Appareils", 4: "Gemmes", 5: "Tissus", 6: "Cuirs",
                      7: "Minerais & métaux", 8: "Viandes", 9: "Herbes", 10: "Élémentaire", 11: "Divers",
                      12: "Enchantement", 13: "Matériaux"}),
    9: ("Recettes", {0: "Livres", 1: "Travail du cuir", 2: "Couture", 3: "Ingénierie", 4: "Forge",
                     5: "Cuisine", 6: "Alchimie", 7: "Secourisme", 8: "Enchantement", 9: "Pêche"}),
    11: ("Carquois", {}),
    12: ("Quête", {}),
    13: ("Clés", {}),
    15: ("Divers", {0: "Camelote", 1: "Réactifs", 2: "Mascottes", 3: "Fêtes", 4: "Autres", 5: "Montures"}),
}
SUFFIXES = {"of the Bear": "de l'ours", "of the Eagle": "de l'aigle", "of the Monkey": "du singe",
            "of the Tiger": "du tigre", "of the Falcon": "du faucon", "of the Wolf": "du loup",
            "of the Whale": "de la baleine", "of the Gorilla": "du gorille", "of the Boar": "du sanglier",
            "of Strength": "de force", "of Agility": "d'agilité", "of Stamina": "d'endurance",
            "of Intellect": "d'intelligence", "of Spirit": "d'esprit", "of Healing": "de soins",
            "of Defense": "de défense", "of Power": "de puissance"}


def lire(url, timeout=90):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def get(path):
    return lire(API + path)


def charger(fichier, defaut):
    try:
        with open(fichier, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return defaut


def ecrire(fichier, data, compact=False):
    with open(fichier, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":") if compact else None,
                  indent=None if compact else 1)


def argent(cu):
    cu = int(round(cu))
    g, s, c = cu // 10000, (cu // 100) % 100, cu % 100
    return f"{g} po {s} pa {c} pc" if g else (f"{s} pa {c} pc" if s else f"{c} pc")


# ------------------------- traduction -------------------------
SOURCES_FR = [
    "https://nether.wowhead.com/forever/tooltip/item/{id}?locale=2",
    "https://nether.wowhead.com/classic/tooltip/item/{id}?locale=2",
    "https://nether.wowhead.com/tooltip/item/{id}?dataEnv=4&locale=2",
]


def traduire(manquants, cache):
    """Cherche le nom français de quelques objets par passage, sur Wowhead."""
    ordre = cache.setdefault("_source", 0)
    faits, echecs = 0, 0
    for iid in manquants[:TRADUCTIONS_PAR_HEURE]:
        if faits >= 10 and echecs == faits:
            print("Wowhead ne répond pas, on réessaiera la prochaine fois.")
            break
        nom = None
        for k in range(len(SOURCES_FR)):
            i = (ordre + k) % len(SOURCES_FR)
            try:
                d = lire(SOURCES_FR[i].format(id=iid), timeout=15)
                if d.get("name"):
                    nom, ordre = d["name"], i
                    break
            except Exception:
                continue
        if nom:
            cache[str(iid)] = nom
        else:
            echecs += 1
            if faits >= 10:
                cache[str(iid)] = {"echec": int(time.time())}
        faits += 1
        time.sleep(0.25)
    cache["_source"] = ordre
    return faits


def nom_fr(iid, nom_en, cache, dico):
    v = cache.get(str(iid))
    if isinstance(v, str) and (v != nom_en or nom_en not in dico):
        return v
    return dico.get(nom_en, nom_en)


# ------------------------- butin (monstres) -------------------------
import re
ZONES = {1: "Dun Morogh", 3: "Terres ingrates", 4: "Terres foudroyées", 8: "Marais des Chagrins",
         10: "Bois de la Pénombre", 11: "Les Paluns", 12: "Forêt d'Elwynn", 14: "Durotar",
         15: "Marécage d'Âprefange", 16: "Azshara", 17: "Les Tarides", 28: "Maleterres de l'Ouest",
         33: "Vallée de Strangleronce", 36: "Montagnes d'Alterac", 38: "Loch Modan", 40: "Marche de l'Ouest",
         41: "Défilé de Deuillevent", 44: "Les Carmines", 45: "Hautes-terres d'Arathi", 46: "Steppes ardentes",
         47: "Les Hinterlands", 51: "Gorge des Vents brûlants", 85: "Clairières de Tirisfal",
         130: "Forêt des Pins-Argentés", 139: "Maleterres de l'Est", 141: "Teldrassil", 148: "Sombrivage",
         215: "Mulgore", 267: "Contreforts de Hautebrande", 331: "Orneval", 357: "Féralas", 361: "Gangrebois",
         400: "Mille pointes", 405: "Désolace", 406: "Les Serres-Rocheuses", 440: "Tanaris",
         490: "Cratère d'Un'Goro", 493: "Reflet-de-Lune", 618: "Berceau-de-l'Hiver", 1377: "Silithus",
         1497: "Fossoyeuse", 1519: "Hurlevent", 1537: "Forgefer", 1637: "Orgrimmar",
         1638: "Les Pitons-du-Tonnerre", 1657: "Darnassus"}
PAGES_ITEM = ["https://www.wowhead.com/forever/fr/item={id}", "https://www.wowhead.com/classic/fr/item={id}"]
LISTES = {"dropped-by": "", "skinned-from": "dépeçage", "pickpocketed-from": "vol à la tire"}


def lire_texte(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "fr-FR,fr"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def extraire_butin(html):
    """Lit les listes « Butin de » / « Dépecé sur » d'une page objet Wowhead."""
    out = []
    for m in re.finditer(r"new Listview\((\{.*?\})\);", html, re.S):
        bloc = m.group(1)
        lid = re.search(r"id:\s*['\"]([\w-]+)['\"]", bloc)
        if not lid or lid.group(1) not in LISTES:
            continue
        d = re.search(r"data:\s*(\[.*\])\s*,?\s*\}\s*$", bloc, re.S) or re.search(r"data:\s*(\[.*?\])\s*[,}]", bloc, re.S)
        if not d:
            continue
        try:
            data = json.loads(d.group(1))
        except Exception:
            try:
                data = json.loads(re.sub(r"([{,])\s*(\w+)\s*:", r'\1"\2":', d.group(1)))
            except Exception:
                continue
        for e in data:
            nom = e.get("name") or ""
            if not nom:
                continue
            pct = e.get("percent")
            if pct is None and e.get("outof"):
                pct = 100 * (e.get("count") or 0) / e["outof"]
            loc = e.get("location") or []
            zone = ", ".join(ZONES.get(z, "") for z in loc[:2] if ZONES.get(z)) if isinstance(loc, list) else ""
            niv = e.get("minlevel"), e.get("maxlevel")
            niv = "" if not niv[0] else (str(niv[0]) if niv[0] == niv[1] or not niv[1] else f"{niv[0]}-{niv[1]}")
            out.append([nom.lstrip("@"), niv, zone, round(pct, 1) if pct is not None else None, LISTES[lid.group(1)]])
    out.sort(key=lambda x: -(x[3] or 0))
    return out[:MONSTRES_MAX]


def chercher_butins(ids, butin):
    faits, vides, echecs = 0, 0, 0
    for iid in ids[:BUTINS_PAR_HEURE]:
        if faits >= 8 and echecs == faits:
            print("Wowhead ne répond pas pour le butin, on réessaiera plus tard.")
            break
        res, ok = [], False
        for url in PAGES_ITEM:
            try:
                html = lire_texte(url.format(id=iid))
                ok = True
                res = extraire_butin(html)
                if res:
                    break
            except Exception:
                continue
        faits += 1
        if not ok:
            echecs += 1
            continue
        butin[str(iid)] = res or 0
        vides += not res
        time.sleep(0.5)
    print(f"Butin : {faits} fiche(s) lue(s), {faits - vides - echecs} avec des monstres, {echecs} échec(s).")


# ------------------------- données -------------------------
def construire_hv(items, hist, cache, dico):
    F = items["fields"]
    c = {k: F.index(k) for k in F}
    imed = hist["fields"].index("med")
    out = []
    for r in items["rows"]:
        g = lambda k: r[c[k]] if k in c else None
        qty, sold = g("qty") or 0, g("sold_per_day") or 0
        prix = g("med") or g("mkt") or g("minp")
        if not prix or (qty <= 0 and sold <= 0):
            continue
        iid, cls, sub = g("id"), g("cls"), g("sub")
        jours = [d[imed] for d in (hist["items"].get(str(iid)) or []) if d and d[imed]]
        sept = jours[-8:-1] if len(jours) >= 8 else jours[:-1]
        moy = round(sum(sept) / len(sept)) if len(sept) >= 3 else None
        cl, subs = CLASSES.get(cls, ("Divers", {}))
        nom = nom_fr(iid, g("name"), cache, dico)
        sfx = g("sfx") or ""
        if sfx:
            nom += " " + SUFFIXES.get(sfx, sfx)
        out.append([iid, g("bkey") or "", nom, g("name"), cl, subs.get(sub, ""), g("icon") or "",
                    round(prix), round(g("chg24") or 0, 1), round(sold, 1), qty, moy,
                    [round(x) for x in jours[-14:]]])
    return out


CHAMPS = ["id", "bkey", "nom", "en", "cat", "sub", "icon", "prix", "chg24", "ventes", "qty", "moy7", "spark"]


def recettes():
    try:
        d = get("recipes")
        rs = d.get("recipes", [])
    except Exception:
        rs = []
    if not rs:
        for p in ["alchemy", "blacksmithing", "cooking", "engineering", "first-aid", "leatherworking",
                  "mining", "tailoring", "enchanting"]:
            try:
                rs += get(f"recipes?profession={p}").get("recipes", [])
            except Exception:
                pass
    return [{"p": r.get("profession"), "prod": r["product"], "qty": r.get("qty") or 1,
             "reag": r.get("reagents") or [], "skill": r.get("skill"), "nom": r.get("name")}
            for r in rs if r.get("product")]


# ------------------------- Discord -------------------------
def discord(titre, desc):
    if not WEBHOOK:
        return
    body = {"username": "Bourse de l'HV", "content": f"<@&{ROLE}>" if ROLE else "",
            "allowed_mentions": {"roles": [ROLE] if ROLE else []},
            "embeds": [{"title": titre, "description": desc, "color": 0xF0B232,
                        "footer": {"text": "Data by Umbral Market · umbralmarket.com/forever"}}]}
    req = urllib.request.Request(WEBHOOK, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": UA})
    urllib.request.urlopen(req, timeout=30)
    time.sleep(1)


def lien_appli():
    return f" · [Ouvrir la Bourse de l'HV]({LIEN_APPLI})" if LIEN_APPLI else ""


def alertes(lignes, faction, etat, maintenant):
    n = 0
    for r in lignes:
        d = dict(zip(CHAMPS, r))
        if ALERTES_ARTISANAT_SEULEMENT and d["cat"] != "Artisanat":
            continue
        if not d["moy7"] or d["prix"] < PRIX_MINI or d["ventes"] < VENTES_MINI or d["qty"] <= 0:
            continue
        if d["prix"] < SEUIL * d["moy7"]:
            continue
        cle = f"{faction}:{d['id']}:{d['bkey']}"
        if maintenant - etat.get(cle, 0) < PAUSE_HEURES * 3600:
            continue
        hausse = round((d["prix"] / d["moy7"] - 1) * 100)
        discord(f"{d['nom']} : +{hausse} %",
                f"**{argent(d['prix'])}** (moyenne 7 j : {argent(d['moy7'])})\n"
                f"Hôtel des ventes : **{NOMS_HV[faction]}** · ≈ {d['ventes']:g} ventes/jour\n"
                f"[Voir l'objet](https://umbralmarket.com/forever/item/{d['id']}){lien_appli()}")
        etat[cle] = maintenant
        n += 1
    return n


def resume(par_hv, etat):
    now = datetime.now(PARIS)
    jour = now.strftime("%Y-%m-%d")
    if now.hour < HEURE_RESUME or etat.get("_resume") == jour:
        return False
    blocs = []
    for faction, lignes in par_hv.items():
        L = [dict(zip(CHAMPS, r)) for r in lignes]
        L = [d for d in L if d["ventes"] >= VENTES_MINI and d["prix"] >= PRIX_MINI and d["qty"] > 0 and d["chg24"] > 0]
        top = sorted(L, key=lambda d: d["chg24"], reverse=True)[:5]
        if top:
            blocs.append(f"**{NOMS_HV[faction]}**\n" + "\n".join(
                f"{i + 1}. {d['nom']} : **+{d['chg24']:g} %** ({argent(d['prix'])})" for i, d in enumerate(top)))
    if blocs:
        discord(f"Résumé du {now.strftime('%d/%m')} : les 5 plus fortes hausses",
                "\n\n".join(blocs) + "\n" + lien_appli().lstrip(" ·"))
    etat["_resume"] = jour
    return True


# ------------------------- programme -------------------------
def main():
    etat = charger(ETAT, {})
    cache = charger(CACHE_FR, {})
    dico = charger("noms_fr.json", {})
    maintenant = time.time()

    sets = {s["set"]: s for s in get(f"houses?region={REGION}")["sets"]}
    os.makedirs(f"{SITE}/data", exist_ok=True)
    for f in ["index.html", "manifest.json", "icon.png"]:
        shutil.copy(f, SITE)

    # 1) lecture des prix (une seule fois par hôtel des ventes)
    brut = {}
    for s in TYPES_SERVEUR:
        info = sets.get(s)
        if not info:
            print(f"Type de serveur {s} introuvable.")
            continue
        for faction in HOTELS:
            house = info["houses"][faction]
            brut[(s, faction)] = (house, get(f"items?region={REGION}&set={s}&faction={faction}"),
                                  get(f"history?region={REGION}&house={house}"))

    # 2) traduction progressive des noms manquants
    vus = set()
    for _, items, _h in brut.values():
        i = items["fields"].index("id")
        vus.update(r[i] for r in items["rows"])
    semaine = 7 * 86400
    manquants = sorted(i for i in vus if not isinstance(cache.get(str(i)), str)
                       and (not isinstance(cache.get(str(i)), dict) or maintenant - cache[str(i)]["echec"] > semaine))
    print(f"{traduire(manquants, cache)} nom(s) traduit(s), {max(0, len(manquants) - TRADUCTIONS_PAR_HEURE)} restant(s).")
    # 2 bis) « Butin de » : d'abord les objets les plus vendus
    butin = cache.setdefault("_butin", {})
    popu = {}
    for _, items, _h in brut.values():
        F = items["fields"]
        i, v = F.index("id"), F.index("sold_per_day") if "sold_per_day" in F else None
        for r in items["rows"]:
            popu[r[i]] = max(popu.get(r[i], 0), (r[v] or 0) if v is not None else 0)
    a_lire = sorted((i for i in popu if str(i) not in butin), key=lambda i: -popu[i])
    chercher_butins(a_lire, butin)
    ecrire(CACHE_FR, cache)
    ecrire(f"{SITE}/data/butin.json", {k: v for k, v in butin.items() if v}, compact=True)

    # 3) données de l'appli + alertes
    index, total, par_hv = [], 0, {}
    for (s, faction), (house, items, hist) in brut.items():
            info = sets[s]
            lignes = construire_hv(items, hist, cache, dico)
            ecrire(f"{SITE}/data/{s}-{faction}.json",
                   {"maj": int(maintenant), "house": house, "taxe": TAXE[faction], "champs": CHAMPS, "objets": lignes},
                   compact=True)
            index.append({"set": s, "label": info.get("label", s), "faction": faction})
            total += alertes(lignes, faction, etat, maintenant)
            if s == TYPES_SERVEUR[0]:
                par_hv[faction] = lignes
    ecrire(f"{SITE}/data/recettes.json", recettes(), compact=True)
    ecrire(f"{SITE}/data/index.json", {"maj": int(maintenant), "hv": index}, compact=True)
    envoye = resume(par_hv, etat)

    etat = {k: v for k, v in etat.items() if k.startswith("_") or maintenant - v < 7 * 86400}
    ecrire(ETAT, etat)
    print(f"{total} alerte(s) envoyée(s){', résumé envoyé' if envoye else ''}.")


if __name__ == "__main__":
    main()
