# -*- coding: ascii -*-
"""Page en lecture seule du registre d'hypotheses. Lit hypotheses.json depuis GitHub (ou une copie locale),
valide chaque fiche et n'affiche que les fiches valides. Aucun acces en ecriture."""
import json
import os
import re

import streamlit as st

URL = "https://raw.githubusercontent.com/EXPERIMENTEUR/registre-hypotheses/main/hypotheses.json"
LOCAL = os.path.join("..", "registre-hypotheses", "hypotheses.json")
TAILLE_MAX = 1000000
STATUTS = {"non_testee": "Non test\u00e9e", "en_cours": "En cours", "corroboree": "Corrobor\u00e9e",
           "refutee": "R\u00e9fut\u00e9e", "non_concluante": "Non concluante"}
OBLIGATOIRES = ["id", "titre", "enonce", "corpus", "prediction", "refutation", "methode", "limites", "statut"]
CONCLUS = {"corroboree", "refutee"}


def _t(s):
    """Texte inoffensif : neutralise le balisage markdown/LaTeX d'un champ venu d'un fichier externe."""
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|<>~$&])", r"\\\1", str(s))


def erreurs_fiche(h, deja):
    """Copie de la validation du depot du registre (valider_hypotheses.py) : a garder synchronisee."""
    e = []
    if not isinstance(h, dict):
        return ["la fiche n'est pas un objet"]
    for k in OBLIGATOIRES:
        if h.get(k) in (None, "", []):
            e.append("champ obligatoire vide ou absent : " + k)
    hid = h.get("id", "")
    if not re.fullmatch(r"H\d{3,}", str(hid)):
        e.append("id invalide")
    if hid in deja:
        e.append("id en double")
    if h.get("statut") not in STATUTS:
        e.append("statut invalide")
    if len(str(h.get("refutation", "")).strip()) < 20:
        e.append("critere de refutation trop court")
    if not isinstance(h.get("corpus", []), list):
        e.append("corpus doit etre une liste")
    hist = h.get("historique", [])
    if not isinstance(hist, list):
        e.append("historique doit etre une liste")
        hist = []
    for ligne in hist:
        if not isinstance(ligne, dict) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(ligne.get("date", ""))):
            e.append("historique : date invalide")
        elif ligne.get("statut") not in STATUTS:
            e.append("historique : statut invalide")
    if h.get("statut") in CONCLUS:
        if not str(h.get("resultat", "")).strip():
            e.append("statut conclusif sans resultat")
        if not str(h.get("donnees", "")).strip():
            e.append("statut conclusif sans donnees precisees")
        if not hist:
            e.append("statut conclusif sans historique date")
    return e


def _telecharger():
    import requests
    r = requests.get(URL, timeout=10)
    r.raise_for_status()
    if len(r.content) > TAILLE_MAX:
        raise ValueError("fichier trop volumineux")
    return r.content.decode("utf-8-sig")


@st.cache_data(ttl=600, show_spinner="Lecture du registre...")
def charger():
    """Retourne (donnees, source, message_erreur)."""
    try:
        return json.loads(_telecharger()), "GitHub (registre-hypotheses)", ""
    except Exception as e:
        erreur = str(e)[:200]
    try:
        with open(LOCAL, encoding="utf-8-sig") as f:
            return json.load(f), "copie locale", "GitHub injoignable (%s)" % erreur
    except Exception:
        return None, "", "Registre indisponible : %s" % erreur


def afficher_registre():
    st.header("Registre d'hypoth\u00e8ses")
    donnees, source, erreur = charger()
    if donnees is None or not isinstance(donnees, dict) or not isinstance(donnees.get("hypotheses"), list):
        st.warning(erreur or "Fichier du registre invalide.")
        return
    if erreur:
        st.info(erreur + " : affichage de la " + source + ".")
    if donnees.get("avertissement"):
        st.info(_t(donnees["avertissement"]))
    valides, rejetees, ids = [], 0, set()
    for h in donnees["hypotheses"]:
        if erreurs_fiche(h, ids):
            rejetees += 1
        else:
            valides.append(h)
        if isinstance(h, dict):
            ids.add(h.get("id"))
    if rejetees:
        st.warning("%d fiche(s) invalide(s) non affich\u00e9e(s) : elles ne respectent pas les r\u00e8gles du registre." % rejetees)
    st.caption("Lecture seule. Source : %s. Les modifications se font par proposition de modification relue sur GitHub." % source)
    if not valides:
        st.write("Aucune hypoth\u00e8se valide \u00e0 afficher.")
        return
    tous_corpus = sorted({c for h in valides for c in h["corpus"]})
    col1, col2 = st.columns(2)
    with col1:
        f_statut = st.multiselect("Statut", list(STATUTS), default=list(STATUTS),
                                  format_func=lambda s: STATUTS[s], key="reg_statut")
    with col2:
        f_corpus = st.multiselect("Corpus", tous_corpus, default=tous_corpus, key="reg_corpus")
    retenues = [h for h in valides if h["statut"] in f_statut and set(h["corpus"]) & set(f_corpus)]
    st.write("%d hypoth\u00e8se(s) affich\u00e9e(s) sur %d." % (len(retenues), len(valides)))
    for h in retenues:
        marque = " \u2014 exemple" if h.get("exemple") else ""
        with st.expander("%s \u00b7 %s \u00b7 %s%s" % (h["id"], _t(h["titre"]), STATUTS[h["statut"]], marque)):
            if h.get("exemple"):
                st.caption("Exemple fourni pour illustrer le format ; cette hypoth\u00e8se n'a pas \u00e9t\u00e9 test\u00e9e.")
            champs = [("\u00c9nonc\u00e9", "enonce"), ("Pr\u00e9diction", "prediction"), ("Crit\u00e8re de r\u00e9futation", "refutation"),
                      ("M\u00e9thode", "methode"), ("Donn\u00e9es utilis\u00e9es", "donnees"), ("R\u00e9sultat", "resultat"),
                      ("Limites", "limites")]
            for titre, cle in champs:
                if str(h.get(cle, "")).strip():
                    st.markdown("**%s** : %s" % (titre, _t(h[cle])))
            st.markdown("**Corpus** : " + ", ".join(_t(c) for c in h["corpus"]))
            for ligne in h.get("historique", []):
                st.markdown("- %s \u00b7 %s \u00b7 %s" % (_t(ligne["date"]), STATUTS[ligne["statut"]], _t(ligne.get("note", ""))))
