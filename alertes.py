"""
Alertes Discord pour l'hôtel des ventes de World of Warcraft: Forever.

Toutes les heures (lancé par GitHub), ce programme :
  1. lit les prix des matériaux d'artisanat (Alliance + neutre) chez Umbral Market,
  2. compare le prix actuel à la moyenne des 7 derniers jours,
  3. envoie un message dans ton salon Discord si le prix dépasse +150 %.

Tu n'as normalement rien à modifier ici, sauf les réglages juste en dessous.
"""
import json
import os
import time
import urllib.request

# ----------------------- RÉGLAGES -----------------------
REGION = "eu"
TYPE_SERVEUR = "B"          # A = JcJ, B = JcE, D = JdR, E = JdR JcJ
HOTELS = ["alliance", "neutral"]   # neutral = hôtel des ventes neutre
SEUIL = 2.5                 # 2.5 = +150 % par rapport à la moyenne 7 jours
PRIX_MINI = 100             # ignore les objets à moins de 1 argent (en cuivre)
ANNONCES_MINI = 3           # ignore les objets avec trop peu d'annonces
PAUSE_HEURES = 12           # pas de nouvelle alerte pour le même objet avant 12 h
LIEN_APPLI = os.environ.get("LIEN_APPLI", "")
# --------------------------------------------------------

API = "https://umbralmarket.com/api/forever/v1/"
WEBHOOK = os.environ.get("DISCORD_WEBHOOK", "")
ROLE = os.environ.get("DISCORD_ROLE_ID", "").strip()   # rôle Discord à mentionner (facultatif)
ETAT = "etat_alertes.json"
NOMS = {"alliance": "Alliance", "neutral": "Neutre", "horde": "Horde"}
try:
    FR = json.load(open("noms_fr.json", encoding="utf-8"))
except Exception:
    FR = {}


def get(path):
    req = urllib.request.Request(API + path, headers={"User-Agent": "BourseHV-Forever/1.0 (alertes Discord entre amis)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def is_trade(cls):
    return cls == 7 or str(cls) == "7" or any(m in str(cls).lower() for m in ("trade", "artisan"))


def argent(cu):
    cu = int(round(cu))
    g, s, c = cu // 10000, (cu // 100) % 100, cu % 100
    return f"{g} po {s} pa {c} pc" if g else (f"{s} pa {c} pc" if s else f"{c} pc")


def verifier(house_id, faction):
    items = get(f"items?region={REGION}&set={TYPE_SERVEUR}&faction={faction}")
    hist = get(f"history?region={REGION}&house={house_id}")
    F = items["fields"]
    col = {k: F.index(k) for k in F}
    imed = hist["fields"].index("med")
    out = []
    for r in items["rows"]:
        if not is_trade(r[col["cls"]]):
            continue
        prix = r[col["med"]] or r[col.get("mkt", col["med"])]
        nb = r[col["n"]] if "n" in col else ANNONCES_MINI
        if not prix or prix < PRIX_MINI or (nb or 0) < ANNONCES_MINI:
            continue
        jours = [d[imed] for d in (hist["items"].get(str(r[col["id"]])) or []) if d and d[imed]]
        jours = jours[-8:-1] if len(jours) >= 8 else jours[:-1]  # 7 jours complets, sans aujourd'hui
        if len(jours) < 3:
            continue
        moy = sum(jours) / len(jours)
        if prix >= SEUIL * moy:
            out.append({"id": r[col["id"]], "nom": FR.get(r[col["name"]], r[col["name"]]), "prix": prix, "moy": moy, "faction": faction})
    return out


def envoyer(a):
    hausse = round((a["prix"] / a["moy"] - 1) * 100)
    desc = (f"**{argent(a['prix'])}** (moyenne 7 j : {argent(a['moy'])})\n"
            f"Hôtel des ventes : **{NOMS[a['faction']]}**\n"
            f"[Voir l'objet](https://umbralmarket.com/forever/item/{a['id']})")
    if LIEN_APPLI:
        desc += f" · [Ouvrir la Bourse de l'HV]({LIEN_APPLI})"
    body = {"username": "Bourse de l'HV",
            "content": f"<@&{ROLE}>" if ROLE else "",
            "allowed_mentions": {"roles": [ROLE] if ROLE else []},
            "embeds": [{
        "title": f"{a['nom']} : +{hausse} %",
        "description": desc, "color": 0xF0B232,
        "footer": {"text": "Data by Umbral Market · umbralmarket.com/forever"}}]}
    req = urllib.request.Request(WEBHOOK, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "BourseHV-Forever/1.0"})
    urllib.request.urlopen(req, timeout=30)
    time.sleep(1)  # Discord n'aime pas les rafales


def main():
    if not WEBHOOK:
        raise SystemExit("Le secret DISCORD_WEBHOOK n'est pas configuré sur GitHub.")
    try:
        etat = json.load(open(ETAT))
    except Exception:
        etat = {}
    sets = get(f"houses?region={REGION}")["sets"]
    s = next(x for x in sets if x["set"] == TYPE_SERVEUR)
    maintenant = time.time()
    total = 0
    for faction in HOTELS:
        for a in verifier(s["houses"][faction], faction):
            cle = f"{faction}:{a['id']}"
            if maintenant - etat.get(cle, 0) < PAUSE_HEURES * 3600:
                continue
            envoyer(a)
            etat[cle] = maintenant
            total += 1
    etat = {k: v for k, v in etat.items() if maintenant - v < 7 * 86400}
    json.dump(etat, open(ETAT, "w"), indent=1)
    print(f"{total} alerte(s) envoyée(s).")


if __name__ == "__main__":
    main()
