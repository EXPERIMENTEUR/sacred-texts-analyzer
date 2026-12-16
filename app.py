import streamlit as st
import spacy
import json
import re
import time
from deep_translator import GoogleTranslator

import os
import subprocess
import tempfile


def _resoudre_donnees():
    """Dossier des textes : le dossier voisin en local, sinon clone du depot de donnees."""
    ici = os.path.dirname(os.path.abspath(__file__))
    local = os.path.abspath(os.path.join(ici, "..", "sacred-texts-json"))
    if os.path.isdir(local):
        return local.replace("\\", "/")
    cible = os.path.join(tempfile.gettempdir(), "sacred-texts-json-v2")
    if not os.path.isdir(os.path.join(cible, ".git")):
        url = os.environ.get("DONNEES_URL", "https://github.com/EXPERIMENTEUR/sacred-texts-json-v2.git")
        try:
            subprocess.run(["git", "clone", "--depth", "1", url, cible], check=True, capture_output=True, timeout=600)
        except Exception as e:
            print("Clonage du depot de donnees impossible :", e)
    return cible.replace("\\", "/")


DATA_DIR = _resoudre_donnees()
try:
    import maj_donnees
    DATA_DIR, VERSION_DONNEES = maj_donnees.actualiser(DATA_DIR)
except Exception:
    VERSION_DONNEES = "inconnue"


st.set_page_config(layout="wide")
st.sidebar.caption("Données : commit " + VERSION_DONNEES)
st.title("Analyseur de textes sacrés")

CATEGORIES_PERSONNALISEES = {
    "DEITY", "PROPHET_FIGURE", "CELESTIAL_BEING", "SACRED_PLACE",
    "SACRED_OBJECT", "CELESTIAL_PHENOMENON", "CONCEPT_KNOWLEDGE", "PEOPLE_GROUP",
    "SYMBOLIC_NUMBER", "ELEMENT", "COLOR_SYMBOLIC", "METAL_MATERIAL",
    "CARDINAL_DIRECTION", "CELESTIAL_BODY", "ANIMAL_SYMBOLIC", "PHYSICAL_DESCRIPTOR",
    "SACRED_EVENT", "RITUAL_PRACTICE", "AFTERLIFE_CONCEPT", "SACRED_TEXT",
    "COSMIC_STRUCTURE", "TIME_CONCEPT", "PLANT_SYMBOLIC", "SOUND_PHENOMENON",
    "BODY_PART_SYMBOLIC", "SOCIAL_ROLE", "KNOWLEDGE_TRANSMISSION", "PHENOMENON_NAMING",
    "NEGATIVE_ENTITY", "LIFESPAN", "VISION_DREAM_STATE", "GENEALOGY", "BUILDING_TYPE",
    "HUMAN_MORPHOLOGY", "ENTITY_MORPHOLOGY", "BEING_OF_LIGHT", "KNOWLEDGE_BEARER"
}

NOMS_AFFICHES = {"NEGATIVE_ENTITY": "DISSIDENT_ENTITY"}


def nom_affiche(label):
    """Nom affiche d'une categorie (neutre) ; la cle technique reste inchangee pour le filtrage."""
    return NOMS_AFFICHES.get(label, label)


ZONES = {
    "Moyen-Orient": ["Tanakh", "Coran", "Livre d'Enoch", "Apocalypse d'Esdras", "Testaments des 12 Patriarches", "Apocalypse de Baruch", "Septante (Brenton)"],
    "Mesopotamie": ["Epopee de Gilgamesh", "Enuma Elish", "Atrahasis"],
    "Iran/Perse": ["Avesta"],
    "Asie du Sud": ["Rigveda (anglais)", "Samaveda (anglais)", "Upanishads"],
    "Afrique": ["Evangile de Thomas", "Pistis Sophia"],
    "Europe": ["Edda poetique"],
    "Amerique du Nord": ["Popol Vuh"],
    "Amerique du Sud": ["Huarochiri (Avila)"],
    "Oceanie": ["Mythologie maorie (Grey)"]
}

CORPUS_VERS_ZONE = {}
for z, liste_corpus in ZONES.items():
    for c in liste_corpus:
        CORPUS_VERS_ZONE[c] = z

@st.cache_resource
def charger_nlp():
    nlp = spacy.load("en_core_web_sm")
    ruler = nlp.add_pipe("entity_ruler", before="ner")
    ruler.from_disk(DATA_DIR + "/patterns_religieux.jsonl")
    return nlp

nlp = charger_nlp()

@st.cache_resource
def charger_nlp_fr():
    try:
        nlp_fr = spacy.load("fr_core_news_sm")
    except OSError:
        return None
    if "ner" in nlp_fr.pipe_names:
        ruler = nlp_fr.add_pipe("entity_ruler", before="ner")
    else:
        ruler = nlp_fr.add_pipe("entity_ruler")
    ruler.from_disk(DATA_DIR + "/patterns_religieux.jsonl")
    return nlp_fr

CORPUS_FRANCAIS = {"Popol Vuh"}

def _nlp_langue(langue):
    if langue == "fr":
        modele = charger_nlp_fr()
        if modele is not None:
            return modele
    return nlp

def _nlp_courant():
    return _nlp_langue(st.session_state.get("langue_nlp", "en"))

st.session_state["langue_nlp"] = "en"

LIVRES_TANAKH = {
    "Genesis": "torah", "Exodus": "torah", "Leviticus": "torah", "Numbers": "torah", "Deuteronomy": "torah",
    "Joshua": "neviim", "Judges": "neviim", "I_Samuel": "neviim", "II_Samuel": "neviim",
    "I_Kings": "neviim", "II_Kings": "neviim", "Isaiah": "neviim", "Jeremiah": "neviim",
    "Ezekiel": "neviim", "Hosea": "neviim", "Joel": "neviim", "Amos": "neviim",
    "Obadiah": "neviim", "Jonah": "neviim", "Micah": "neviim", "Nahum": "neviim",
    "Habakkuk": "neviim", "Zephaniah": "neviim", "Haggai": "neviim", "Zechariah": "neviim", "Malachi": "neviim",
    "Psalms": "ketuvim", "Proverbs": "ketuvim", "Job": "ketuvim", "Song_of_Songs": "ketuvim",
    "Ruth": "ketuvim", "Lamentations": "ketuvim", "Ecclesiastes": "ketuvim", "Esther": "ketuvim",
    "Daniel": "ketuvim", "Ezra": "ketuvim", "Nehemiah": "ketuvim", "I_Chronicles": "ketuvim", "II_Chronicles": "ketuvim"
}

@st.cache_data
def charger_coran():
    with open(DATA_DIR + "/coran/Coran_Anglais.json", "r", encoding="utf-8") as f:
        data = json.load(f)
    return data["quran"]

_RX_I = re.compile(r"<(/?)i(?=[\s>])", re.I)

def _separer_notes(texte):
    """Retire les notes <i class="footnote">...</i> en comptant les <i> imbriques.
    Retourne (texte sans notes, liste des notes en HTML)."""
    debut = '<i class="footnote">'
    sortie, notes, i = [], [], 0
    while True:
        j = texte.find(debut, i)
        if j < 0:
            sortie.append(texte[i:])
            break
        sortie.append(texte[i:j])
        k = j + len(debut)
        prof = 1
        fin_note = len(texte)
        while prof > 0:
            m = _RX_I.search(texte, k)
            if not m:
                k = len(texte)
                break
            prof += -1 if m.group(1) else 1
            if prof == 0:
                fin_note = m.start()
            fin = texte.find(">", m.end())
            k = len(texte) if fin < 0 else fin + 1
        notes.append(texte[j + len(debut):fin_note])
        i = k
    return "".join(sortie), notes

def nettoyer(texte):
    propre, _ = _separer_notes(texte)
    propre = re.sub(r'<sup class="footnote-marker">.*?</sup>', "", propre)
    propre = re.sub(r"<br\s*/?>|</span>", " ", propre, flags=re.I)
    propre = re.sub(r"<[^>]+>", "", propre)
    propre = re.sub(r"={2,}[^=]*={2,}", "", propre)
    propre = re.sub(r"[⌈⌉]", "", propre)
    propre = re.sub(r"\n+", " ", propre)
    propre = re.sub(r"\s{2,}", " ", propre)
    return propre.strip()

FICHIER_TRADUCTIONS = "traductions_fr.json"

@st.cache_resource
def _memoire_traductions():
    import os
    if os.path.exists(FICHIER_TRADUCTIONS):
        try:
            with open(FICHIER_TRADUCTIONS, "r", encoding="utf-8-sig") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def _sauver_traductions(memoire):
    with open(FICHIER_TRADUCTIONS, "w", encoding="utf-8") as f:
        json.dump(memoire, f, ensure_ascii=False)

ERREUR_TRADUCTION = {"detail": ""}

def _cle_deepl():
    import os
    return os.environ.get("DEEPL_API_KEY", "").strip()

def _traduire_deepl(texte, cle):
    import requests
    url = "https://api-free.deepl.com/v2/translate" if cle.endswith(":fx") else "https://api.deepl.com/v2/translate"
    for attente in (0, 3, 10):
        time.sleep(attente)
        try:
            r = requests.post(url, headers={"Authorization": "DeepL-Auth-Key " + cle},
                              json={"text": [texte], "source_lang": "EN", "target_lang": "FR"}, timeout=30)
            if r.status_code == 200:
                return r.json()["translations"][0]["text"]
            if r.status_code == 456:
                ERREUR_TRADUCTION["detail"] = "quota DeepL du mois epuise (code 456)"
                return None
            if r.status_code in (401, 403):
                ERREUR_TRADUCTION["detail"] = "cle DeepL refusee (code %d)" % r.status_code
                return None
            ERREUR_TRADUCTION["detail"] = "DeepL a repondu le code %d" % r.status_code
        except Exception as e:
            ERREUR_TRADUCTION["detail"] = "DeepL injoignable : %s" % e
    return None

def _traduire_google(texte):
    for attente in (0, 5, 20):
        time.sleep(attente)
        try:
            fr = GoogleTranslator(source="en", target="fr").translate(texte)
            if fr:
                return fr
        except Exception as e:
            ERREUR_TRADUCTION["detail"] = "Google : %s" % e
    return None

def traduire_francais(texte):
    """Retourne (traduction, appel_reseau). traduction vaut None en cas d'echec : un echec n'est jamais memorise."""
    memoire = _memoire_traductions()
    if texte in memoire:
        return memoire[texte], False
    cle = _cle_deepl()
    fr = _traduire_deepl(texte, cle) if cle else _traduire_google(texte)
    if fr:
        memoire[texte] = fr
        _sauver_traductions(memoire)
        return fr, True
    return None, True

def afficher_analyse_avec_versets(liste_versets):
    _deja_fr = st.session_state.get("langue_nlp", "en") == "fr"
    if _deja_fr:
        st.caption("Texte deja en francais : pas de traduction automatique.")
    afficher_fr = (not _deja_fr) and st.checkbox("Afficher en français (traduction automatique)", key="trad_checkbox")

    st.subheader("Texte (ligne par ligne)")
    blocage, restantes, appels = False, 0, 0
    for numero, texte_verset in liste_versets:
        texte_affiche = texte_verset
        if afficher_fr:
            if texte_verset in _memoire_traductions():
                texte_affiche = _memoire_traductions()[texte_verset]
            elif blocage or appels >= 60:
                restantes += 1
            else:
                fr, _ = traduire_francais(texte_verset)
                appels += 1
                if fr is None:
                    blocage = True
                    restantes += 1
                else:
                    texte_affiche = fr
                    time.sleep(0.2 if _cle_deepl() else 1.0)
        st.write(f"**Ligne {numero}.** {texte_affiche}")

    if afficher_fr:
        st.caption("Moteur de traduction : " + ("DeepL" if _cle_deepl() else "Google (aucune cle DeepL trouvee dans DEEPL_API_KEY)"))
        if blocage:
            st.warning("Google limite temporairement les requetes de traduction. Attendez quelques minutes, puis cliquez sur 'Poursuivre la traduction'. Les lignes deja traduites sont memorisees. Detail : " + ERREUR_TRADUCTION["detail"])
        elif restantes:
            st.info(f"{restantes} ligne(s) restent en anglais : la traduction se fait par tranches de 60 lignes. Cliquez sur 'Poursuivre la traduction'.")
        if blocage or restantes:
            st.button("Poursuivre la traduction", key="trad_suite")
        st.caption("Traduction automatique — l'analyse ci-dessous reste basee sur le texte anglais original.")

    st.subheader("Entites detectees, avec numero de ligne")
    resultats = []
    for numero, texte_verset in liste_versets:
        doc = _nlp_courant()(texte_verset)
        for ent in doc.ents:
            if ent.label_ in CATEGORIES_PERSONNALISEES:
                resultats.append((numero, ent.text, ent.label_))

    if resultats:
        for numero, texte_ent, label in resultats:
            label = nom_affiche(label)
            st.write(f"**Ligne {numero}** — {texte_ent} — {label}")
    else:
        st.write("Aucune entite personnalisee detectee.")

    if st.session_state.get("langue_nlp", "en") != "fr":
        with st.expander("Graphe des liens entre entites (proximite dans le texte)"):
            try:
                from graphe_personnages import afficher_graphe_passage
            except ImportError:
                st.warning("Module graphe_personnages.py introuvable.")
            else:
                afficher_graphe_passage(liste_versets, _nlp_courant())

def afficher_analyse_globale(texte_complet):
    _deja_fr = st.session_state.get("langue_nlp", "en") == "fr"
    if _deja_fr:
        st.caption("Texte deja en francais : pas de traduction automatique.")
    afficher_fr = (not _deja_fr) and st.checkbox("Afficher en français (traduction automatique)", key="trad_checkbox")

    doc = _nlp_courant()(texte_complet)
    ents_filtrees = [e for e in doc.ents if e.label_ in CATEGORIES_PERSONNALISEES]

    st.subheader("Texte")
    if afficher_fr:
        with st.spinner("Traduction en cours..."):
            morceaux = [texte_complet[i:i+4500] for i in range(0, len(texte_complet), 4500)]
            morceaux_traduits = []
            echec = False
            for m in morceaux:
                fr, reseau = traduire_francais(m)
                if fr is None:
                    echec = True
                    break
                morceaux_traduits.append(fr)
                if reseau:
                    time.sleep(1.5)
            morceaux_traduits += morceaux[len(morceaux_traduits):]
            texte_fr = " ".join(morceaux_traduits)
            if echec:
                st.warning("Google limite temporairement les requetes de traduction : la fin du texte reste en anglais. Reessayez dans quelques minutes (les parties deja traduites sont memorisees). Detail : " + ERREUR_TRADUCTION["detail"])
        st.write(texte_fr)
        st.caption("Traduction automatique — l'analyse ci-dessous reste basee sur le texte anglais original.")
    else:
        st.write(texte_complet)

    st.caption("Ce corpus n'est pas decoupe par verset dans les donnees source : la position exacte n'est pas disponible, seulement la presence dans le texte.")
    st.subheader("Entites detectees (categories personnalisees uniquement)")
    if ents_filtrees:
        for ent in ents_filtrees:
            st.write(f"**{ent.text}** — {nom_affiche(ent.label_)}")
    else:
        st.write("Aucune entite personnalisee detectee.")

    with st.expander("Graphe des liens entre entites (proximite dans le texte)"):
        try:
            from graphe_personnages import afficher_graphe_passage
        except ImportError:
            st.warning("Module graphe_personnages.py introuvable.")
        else:
            _phrases = [p for p in re.split(r"(?<=[.!?])\s+", texte_complet) if p.strip()]
            _blocs = [(str(i // 3 + 1), " ".join(_phrases[i:i + 3])) for i in range(0, len(_phrases), 3)]
            afficher_graphe_passage(_blocs, _nlp_courant(), unite="bloc de 3 phrases")

def textes_tanakh_complet():
    resultats = []
    for livre, dossier in LIVRES_TANAKH.items():
        try:
            with open(f"{DATA_DIR}/{dossier}/{livre}.json", "r", encoding="utf-8") as f:
                data = json.load(f)
            for i, chapitre_versets in enumerate(data["text"]):
                texte_ch = " ".join(nettoyer(v) for v in chapitre_versets)
                if texte_ch.strip():
                    resultats.append((f"Tanakh - {livre} {i+1}", texte_ch))
        except Exception:
            continue
    return resultats

def textes_coran_complet():
    resultats = []
    versets_coran = charger_coran()
    chapitres = sorted(set(v["chapter"] for v in versets_coran))
    for ch in chapitres:
        versets_ch = [nettoyer(v["text"]) for v in versets_coran if v["chapter"] == ch]
        texte_ch = " ".join(versets_ch)
        if texte_ch.strip():
            resultats.append((f"Coran - Sourate {ch}", texte_ch))
    return resultats

_RX_GLOSE_CHARLES = re.compile(r"\s*\((?:i\.\s?e\.|lit\.|literally|see\b|cf\.|Gk\.|Greek|Eth\.|Ethiopic|Heb\.)[^()]{0,300}\)")

def _retirer_gloses_charles(texte):
    gloses = [g.strip() for g in _RX_GLOSE_CHARLES.findall(texte)]
    return _RX_GLOSE_CHARLES.sub("", texte), gloses

def textes_enoch_complet():
    resultats = []
    for chapitre in range(1, 110):
        numero_fichier = f"{chapitre:02d}"
        try:
            with open(f"{DATA_DIR}/enoch/Chapter_{numero_fichier}.json", "r", encoding="utf-8-sig") as f:
                data = json.load(f)
            texte_brut = data["text"]
            texte_sans_titres = re.sub(r"={2,}[^=]*={2,}", "", texte_brut)
            texte_sans_titres = re.sub(r"CHAPTER [IVXLC]+\.", "", texte_sans_titres)
            texte_sans_titres, _ = _retirer_gloses_charles(texte_sans_titres)
            texte_ch = nettoyer(texte_sans_titres)
            if texte_ch.strip():
                resultats.append((f"Livre d'Enoch - Chapitre {chapitre}", texte_ch))
        except Exception:
            continue
    return resultats

def textes_rigveda_complet():
    resultats = []
    for num_livre in range(1, 11):
        num_str = f"{num_livre:02d}"
        try:
            with open(f"{DATA_DIR}/vedas/rigveda_anglais/Book_{num_str}.json", "r", encoding="utf-8") as f:
                data = json.load(f)
            for hymne in data["hymns"]:
                texte_h = nettoyer(hymne["text"])
                if texte_h.strip():
                    resultats.append((f"Rigveda - Livre {num_str} - {hymne['title']}", texte_h))
        except Exception:
            continue
    return resultats

def textes_samaveda_complet():
    resultats = []
    for num_livre in range(1, 16):
        num_str = f"{num_livre:02d}"
        try:
            with open(f"{DATA_DIR}/vedas/samaveda_anglais/Book_{num_str}.json", "r", encoding="utf-8") as f:
                data = json.load(f)
            for entree in data["data"]:
                texte_e = nettoyer(entree["content"])
                if texte_e.strip():
                    resultats.append((f"Samaveda - Livre {num_str} - {entree['chapter']}", texte_e))
        except Exception:
            continue
    return resultats

def textes_esdras_complet():
    resultats = []
    try:
        with open(DATA_DIR + "/2esdras_complete.json", "r", encoding="utf-8") as f:
            data = json.load(f)
        for chapitre_data in data["chapters"]:
            texte_ch = " ".join(nettoyer(v["text"]) for v in chapitre_data["verses"])
            if texte_ch.strip():
                resultats.append((f"Apocalypse d'Esdras - Chapitre {chapitre_data['chapter']}", texte_ch))
    except Exception:
        pass
    return resultats

_RX_TITRE_GILG = re.compile(r"^(THE [A-Z ]+TABLET\.?|Column [IVX]+ ?\.?|[IVX]+\.?|\d+\.?)$")

def _separer_gilgamesh(texte):
    """Classe les paragraphes : texte / notes d'editeur '( ... )' / titres.
    Retourne (texte, notes, titres)."""
    corps, notes, titres = [], [], []
    for p in re.split(r"\n\s*\n", texte):
        p = re.sub(r"\s+", " ", p).strip()
        if not p:
            continue
        if p.startswith("( "):
            notes.append(p)
        elif _RX_TITRE_GILG.match(p) or (len(p.split()) <= 6 and p.isupper()):
            titres.append(p)
        else:
            corps.append(p)
    return "\n\n".join(corps), notes, titres

def textes_gilgamesh_complet():
    resultats = []
    try:
        with open(DATA_DIR + "/gilgamesh_complete.json", "r", encoding="utf-8") as f:
            data = json.load(f)
        for tablette in data["tablets"]:
            texte_t = nettoyer(_separer_gilgamesh(tablette["text"])[0])
            if texte_t.strip():
                resultats.append((f"Gilgamesh - Tablette {tablette['tablet']}", texte_t))
    except Exception:
        pass
    return resultats

def textes_thomas_complet():
    resultats = []
    try:
        with open(DATA_DIR + "/thomas_complete.json", "r", encoding="utf-8") as f:
            data = json.load(f)
        for logion in data["sayings"]:
            texte_l = nettoyer(logion["text"])
            if texte_l.strip():
                resultats.append((f"Thomas - Logion {logion['saying']}", texte_l))
    except Exception:
        pass
    return resultats

def charger_vendidad():
    with open(DATA_DIR + "/vendidad_darmesteter.json", "r", encoding="utf-8") as f:
        return json.load(f)

def _etiquette_verset(p):
    if p.get("n") is None:
        return "-"
    if p.get("n_fin") and p["n_fin"] != p["n"]:
        return f"{p['n']}-{p['n_fin']}"
    return str(p["n"])

def charger_yashts():
    with open(DATA_DIR + "/yashts_darmesteter.json", "r", encoding="utf-8") as f:
        return json.load(f)

def _yashts_dispo():
    import os
    return os.path.exists(DATA_DIR + "/yashts_darmesteter.json")

def charger_sn():
    with open(DATA_DIR + "/sirozah_nyayis_darmesteter.json", "r", encoding="utf-8") as f:
        return json.load(f)

def _sn_dispo():
    import os
    return os.path.exists(DATA_DIR + "/sirozah_nyayis_darmesteter.json")

def _parties_avesta():
    parties = ["Vendidad", "Yashts"]
    if _sn_dispo():
        parties += ["Sirozahs", "Nyayishes"]
    if _mills_dispo():
        parties += ["Gathas", "Yasna", "Visparad", "Afrinagan", "Gahs", "Fragments"]
    else:
        parties += ["Yasna"]
    return parties

FICHES_CHEMIN = DATA_DIR + "/metadonnees_corpus.json"

def _norm_nom(s):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")

def _fmt_an(a):
    if a is None:
        return "?"
    return f"{-a} av. J.-C." if a < 0 else f"{a} ap. J.-C."

def _fmt_plage(d, f):
    if d is None and f is None:
        return "non datee"
    if d == f:
        return _fmt_an(d)
    return f"{_fmt_an(d)} - {_fmt_an(f)}"

def _trouver_fiche(corpus):
    import os
    if not os.path.exists(FICHES_CHEMIN):
        return None, False
    with open(FICHES_CHEMIN, "r", encoding="utf-8") as fh:
        fiches = json.load(fh)["fiches"]
    cible = _norm_nom(corpus)
    for fi in fiches:
        if any(_norm_nom(n) == cible for n in [fi["corpus"]] + fi.get("aliases", [])):
            return fi, True
    for fi in fiches:
        for n in [fi["corpus"]] + fi.get("aliases", []):
            nn = _norm_nom(n)
            if nn and (nn in cible or cible in nn):
                return fi, True
    return None, True

def afficher_fiche(corpus):
    fi, dispo = _trouver_fiche(corpus)
    if not dispo:
        return
    with st.expander("Fiche du texte : datation, transmission et sources"):
        if fi is None:
            st.caption("Pas de fiche pour ce corpus pour l'instant.")
            return
        libelle = {"consensus": "consensus", "debattu": "debattu", "tres_incertain": "tres incertain"}
        comp = fi["composition"]
        st.markdown(f"**Langue d'origine :** {fi['langue_origine']}")
        st.markdown(f"**Composition :** {_fmt_plage(comp['debut'], comp['fin'])} ({libelle.get(comp['accord'], comp['accord'])}). {comp['note']}")
        if fi["positions"]:
            st.markdown("**Positions des specialistes :**")
            for p in fi["positions"]:
                st.markdown(f"- {p['auteur']} : {_fmt_plage(p['debut'], p['fin'])}" + (f" - {p['note']}" if p["note"] else ""))
        if fi["couches"]:
            st.markdown("**Couches du texte :**")
            for c in fi["couches"]:
                st.markdown(f"- {c['nom']} : {_fmt_plage(c['debut'], c['fin'])} ({libelle.get(c['accord'], c['accord'])})" + (f" - {c['note']}" if c["note"] else ""))
        if fi["transmission"]:
            st.markdown("**Transmission :**")
            for t in fi["transmission"]:
                st.markdown(f"- {t}")
        for v in fi["a_verifier"]:
            st.warning("A verifier : " + v)
        if fi["sources"]:
            st.markdown("**Sources :** " + " ; ".join(f"[{s['titre']}]({s['url']})" for s in fi["sources"]))
        st.caption("Les dates sont des fourchettes de composition (negatives = avant J.-C.), pas des certitudes ; les desaccords sont montres tels quels.")

PARTIES_MILLS = ["Gathas", "Yasna", "Visparad", "Afrinagan", "Gahs", "Fragments"]

def charger_mills():
    with open(DATA_DIR + "/mills_avesta.json", "r", encoding="utf-8") as f:
        return json.load(f)

def _mills_dispo():
    import os
    return os.path.exists(DATA_DIR + "/mills_avesta.json")

def _etiquette_mills(p):
    e = _etiquette_verset(p)
    if p.get("n_imprime"):
        e += f" [imprime {p['n_imprime']}]"
    return e

def textes_avesta_complet():
    resultats = []
    try:
        with open(DATA_DIR + "/avesta_complete.json", "r", encoding="utf-8") as f:
            data = json.load(f)
        try:
            for fg in charger_vendidad()["fargards"]:
                t = nettoyer(" ".join(p["text"] for p in fg["paragraphs"] if p["kind"] == "texte"))
                if t.strip():
                    resultats.append((f"Avesta - Vendidad - Fargard {fg['fargard']}", t))
        except Exception:
            for sec in data["vendidad"]:
                t = nettoyer(sec["text"])
                if t.strip():
                    resultats.append((f"Avesta - Vendidad - Fargard {sec['fargard']}", t))
        try:
            for y in charger_yashts()["yashts"]:
                t = nettoyer(" ".join(p["text"] for p in y["paragraphs"] if p["kind"] in ("texte", "formule")))
                if t.strip():
                    resultats.append((f"Avesta - Yasht {y['id']} {y['titre']}", t))
        except Exception:
            for sec in data["yashts"]:
                t = nettoyer(sec["text"])
                if t.strip():
                    resultats.append((f"Avesta - Yasht {sec['yasht_numero']} {sec['yasht_nom'].title()}", t))
        try:
            for sec in charger_mills()["sections"]:
                t = nettoyer(" ".join(p["text"] for p in sec["paragraphs"] if p["kind"] == "texte"))
                if t.strip():
                    resultats.append((f"Avesta - {sec['groupe']} - {sec['titre']}", t))
        except Exception:
            for i, sec in enumerate(data["yasna"], start=1):
                t = nettoyer(sec["text"])
                if t.strip():
                    resultats.append((f"Avesta - Yasna - Bloc {i} (en-tete {sec['yasna_entete_courante']})", t))
    except Exception:
        pass
    return resultats

def textes_testaments_complet():
    resultats = []
    try:
        with open(DATA_DIR + "/testaments_12_patriarches_complete.json", "r", encoding="utf-8") as f:
            data = json.load(f)
        for testament in data["testaments"]:
            for chap in testament["chapters"]:
                t = nettoyer(chap["text"])
                if t.strip():
                    resultats.append((f"Testament de {testament['patriarch']} - ch. {chap['chapter']}", t))
    except Exception:
        pass
    return resultats

def textes_baruch_complet():
    resultats = []
    try:
        with open(DATA_DIR + "/baruch_complete.json", "r", encoding="utf-8") as f:
            data = json.load(f)
        for livre in data["livres"]:
            nom = "2 Baruch" if livre["title"].startswith("2") else "3 Baruch"
            for chap in livre["chapters"]:
                t = nettoyer(chap["text"])
                if t.strip():
                    resultats.append((f"{nom} - {chap['chapter']}", t))
    except Exception:
        pass
    return resultats

def paragraphes_upanishad(texte):
    t = texte.replace("__NOTOC__", "")
    t = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", t)
    t = re.sub(r"={2,}[^=\n]*={2,}", "", t)
    t = re.sub(r"'{2,}", "", t)
    return [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", t) if p.strip()]

def charger_upanishads():
    import os
    dossier = DATA_DIR + "/upanishads"
    resultat = []
    for nom in sorted(os.listdir(dossier)):
        if nom.endswith(".json"):
            with open(os.path.join(dossier, nom), "r", encoding="utf-8-sig") as f:
                d = json.load(f)
            paras = paragraphes_upanishad(d.get("text", ""))
            exclus = set(d.get("commentaire_traducteur", [])) | set(d.get("bruit", []))
            paras = [p for p in paras if p not in exclus]
            if paras:
                resultat.append((nom[:-5].replace("_", " "), paras))
    return resultat

def extras_upanishad(nom_affiche):
    import os
    chemin = os.path.join(DATA_DIR + "/upanishads", nom_affiche.replace(" ", "_") + ".json")
    try:
        with open(chemin, "r", encoding="utf-8-sig") as f:
            d = json.load(f)
        return d.get("commentaire_traducteur", []), d.get("notes", [])
    except Exception:
        return [], []

def textes_upanishads_complet():
    resultats = []
    try:
        for nom, paras in charger_upanishads():
            for i, p in enumerate(paras, 1):
                resultats.append((f"{nom} - {i}", p))
    except Exception:
        pass
    return resultats

def charger_enuma():
    with open(DATA_DIR + "/enuma_elish_complete.json", "r", encoding="utf-8") as f:
        return json.load(f)

def textes_enuma_complet():
    resultats = []
    try:
        for tab in charger_enuma()["tablets"]:
            t = " ".join(l["text"] for l in tab["lines"] if "n" in l)
            if t.strip():
                resultats.append((f"Enuma Elish - Tablette {tab['tablet']}", nettoyer(t)))
    except Exception:
        pass
    return resultats

def charger_atrahasis():
    with open(DATA_DIR + "/atrahasis_complete.json", "r", encoding="utf-8") as f:
        return json.load(f)

def vers_atrahasis(section):
    return [e for e in section["entries"] if e.get("kind") != "colophon" and re.search(r"[A-Za-z]{2}", e["text"])]

def textes_atrahasis_complet():
    resultats = []
    try:
        for sec in charger_atrahasis()["sections"]:
            t = " ".join(e["text"] for e in vers_atrahasis(sec))
            if t.strip():
                resultats.append((f"Atrahasis - {sec['id']}", nettoyer(t)))
    except Exception:
        pass
    return resultats

def charger_edda():
    with open(DATA_DIR + "/edda_complete.json", "r", encoding="utf-8") as f:
        return json.load(f)

TYPES_TEXTE_EDDA = ("stanza", "verse", "prose", "locuteur")

def items_edda(poeme):
    return [i for i in poeme["items"] if i["kind"] in TYPES_TEXTE_EDDA]

def textes_edda_complet():
    resultats = []
    try:
        for p in charger_edda()["poems"]:
            t = " ".join(i["text"] for i in items_edda(p))
            if t.strip():
                resultats.append((f"Edda - {p['id']}", nettoyer(t)))
    except Exception:
        pass
    return resultats

def charger_popol():
    with open(DATA_DIR + "/popol_vuh_complete.json", "r", encoding="utf-8") as f:
        return json.load(f)

def chapitres_popol(data):
    res = []
    for pt in data["parts"]:
        for ch in pt["chapters"]:
            if ch["paragraphs"]:
                if pt["part"] == 0:
                    nom = "Preambule"
                else:
                    nom = f"Partie {pt['part']} - chapitre {ch['chapter']}"
                res.append((nom, ch["paragraphs"]))
    return res

def textes_popol_complet():
    resultats = []
    try:
        for nom, paras in chapitres_popol(charger_popol()):
            resultats.append((f"Popol Vuh - {nom}", nettoyer(" ".join(paras))))
    except Exception:
        pass
    return resultats

def charger_septante():
    with open(DATA_DIR + "/septuagint_complete.json", "r", encoding="utf-8") as f:
        return json.load(f)

def textes_septante_complet():
    resultats = []
    try:
        for livre in charger_septante()["books"]:
            for chap in livre["chapters"]:
                t = " ".join(v["text"] for v in chap["verses"])
                if t.strip():
                    resultats.append((f"Septante - {livre['title']} {chap['chapter']}", nettoyer(t)))
    except Exception:
        pass
    return resultats

def charger_pistis():
    with open(DATA_DIR + "/pistis_sophia_complete.json", "r", encoding="utf-8") as f:
        return json.load(f)

def etiquette_pistis(p):
    f = p.get("folios")
    if f:
        return f"{p['n']} (f. {f[0]}-{f[-1]})" if len(f) > 1 else f"{p['n']} (f. {f[0]})"
    return str(p["n"])

def textes_pistis_complet():
    resultats = []
    try:
        for doc in charger_pistis()["documents"]:
            for p in doc["paragraphs"]:
                if p["kind"] == "texte":
                    resultats.append((f"Pistis Sophia - Document {doc['id']} par. {p['n']}", nettoyer(p["text"])))
    except Exception:
        pass
    return resultats

def charger_huarochiri():
    with open(DATA_DIR + "/huarochiri_avila_complete.json", "r", encoding="utf-8") as f:
        return json.load(f)

def textes_huarochiri_complet():
    resultats = []
    try:
        for chap in charger_huarochiri()["chapters"]:
            t = " ".join(p["text"] for p in chap["paragraphs"] if p["kind"] == "texte")
            if t.strip():
                resultats.append((f"Huarochiri (Avila) - Chapitre {chap['roman']}", nettoyer(t)))
    except Exception:
        pass
    return resultats

def charger_grey():
    with open(DATA_DIR + "/grey_polynesian_complete.json", "r", encoding="utf-8") as f:
        return json.load(f)

def textes_grey_complet():
    resultats = []
    try:
        for lg in charger_grey()["legends"]:
            t = " ".join(p["text"] for p in lg["paragraphs"])
            if t.strip():
                resultats.append((f"Grey - {lg['title']}", nettoyer(t)))
    except Exception:
        pass
    return resultats

CHARGEURS_PAR_CORPUS = {
    "Tanakh": (textes_tanakh_complet, "Moyen-Orient"),
    "Coran": (textes_coran_complet, "Moyen-Orient"),
    "Livre d'Enoch": (textes_enoch_complet, "Moyen-Orient"),
    "Apocalypse d'Esdras": (textes_esdras_complet, "Moyen-Orient"),
    "Rigveda (anglais)": (textes_rigveda_complet, "Asie du Sud"),
    "Samaveda (anglais)": (textes_samaveda_complet, "Asie du Sud"),
    "Epopee de Gilgamesh": (textes_gilgamesh_complet, "Mesopotamie"),
    "Evangile de Thomas": (textes_thomas_complet, "Afrique"),
    "Avesta": (textes_avesta_complet, "Iran/Perse"),
    "Testaments des 12 Patriarches": (textes_testaments_complet, "Moyen-Orient"),
    "Apocalypse de Baruch": (textes_baruch_complet, "Moyen-Orient"),
    "Upanishads": (textes_upanishads_complet, "Asie du Sud"),
    "Enuma Elish": (textes_enuma_complet, "Mesopotamie"),
    "Atrahasis": (textes_atrahasis_complet, "Mesopotamie"),
    "Edda poetique": (textes_edda_complet, "Europe"),
    "Popol Vuh": (textes_popol_complet, "Amerique du Nord"),
    "Septante (Brenton)": (textes_septante_complet, "Moyen-Orient"),
    "Pistis Sophia": (textes_pistis_complet, "Afrique"),
    "Huarochiri (Avila)": (textes_huarochiri_complet, "Amerique du Sud"),
    "Mythologie maorie (Grey)": (textes_grey_complet, "Oceanie"),
}

@st.cache_data(show_spinner=False)
def scanner_tous_les_corpus():
    resultats_bruts = {}

    tous_les_textes = []
    for nom_corpus, (fonction_chargement, zone) in CHARGEURS_PAR_CORPUS.items():
        for source_label, texte in fonction_chargement():
            tous_les_textes.append((nom_corpus, zone, source_label, texte))

    barre = st.progress(0, text="Analyse en cours...")
    total = len(tous_les_textes)

    textes_bruts = [t[3] for t in tous_les_textes]
    langues = ["fr" if t[0] in CORPUS_FRANCAIS else "en" for t in tous_les_textes]
    docs = [None] * len(textes_bruts)
    for lg in ("en", "fr"):
        idx = [i for i, l in enumerate(langues) if l == lg]
        if idx:
            for i, d in zip(idx, _nlp_langue(lg).pipe([textes_bruts[i] for i in idx], batch_size=100)):
                docs[i] = d

    for i, (doc, (nom_corpus, zone, source_label, texte)) in enumerate(zip(docs, tous_les_textes)):
        for ent in doc.ents:
            if ent.label_ in CATEGORIES_PERSONNALISEES:
                cle = f"{ent.text.lower()}|||{ent.label_}"
                if cle not in resultats_bruts:
                    resultats_bruts[cle] = {"occurrences": 0, "corpus": [], "zones": []}
                resultats_bruts[cle]["occurrences"] += 1
                if nom_corpus not in resultats_bruts[cle]["corpus"]:
                    resultats_bruts[cle]["corpus"].append(nom_corpus)
                if zone not in resultats_bruts[cle]["zones"]:
                    resultats_bruts[cle]["zones"].append(zone)
        if i % 50 == 0:
            barre.progress(min(i / total, 1.0), text=f"Analyse en cours... {i}/{total} textes traites")

    barre.progress(1.0, text="Termine !")
    barre.empty()

    return resultats_bruts

def afficher_recoupement():
    st.subheader("Recoupement des patterns a travers tous les corpus")
    st.caption("Ce scan analyse la totalite des textes de tous les corpus branches. Premiere execution : peut prendre 1 a 3 minutes. Les executions suivantes sont instantanees (mise en cache).")

    if st.button("Lancer / relancer le scan complet"):
        st.cache_data.clear()

    resultats = scanner_tous_les_corpus()

    st.success(f"{len(resultats)} entites uniques detectees a travers {len(CHARGEURS_PAR_CORPUS)} corpus.")

    st.subheader("Top 20 des symboles les plus frequents (tous corpus confondus)")
    classement = sorted(
        [(cle.split("|||")[0], nom_affiche(cle.split("|||")[1]), infos["occurrences"]) for cle, infos in resultats.items()],
        key=lambda x: -x[2]
    )[:20]

    if classement:
        import pandas as pd
        df_classement = pd.DataFrame(classement, columns=["Symbole", "Categorie", "Occurrences"])
        st.bar_chart(df_classement.set_index("Symbole")["Occurrences"])
        st.dataframe(df_classement, use_container_width=True)

    recherche = st.text_input("Filtrer par mot ou categorie (optionnel)", key="filtre_recoupement")

    lignes = []
    for cle, infos in resultats.items():
        texte_ent, label = cle.split("|||")
        if len(infos["corpus"]) < 2:
            continue
        lignes.append({
            "Entite": texte_ent,
            "Categorie": nom_affiche(label),
            "Occurrences": infos["occurrences"],
            "Corpus": ", ".join(sorted(infos["corpus"])),
            "Zones": ", ".join(sorted(infos["zones"]))
        })

    lignes.sort(key=lambda x: -x["Occurrences"])

    if recherche:
        recherche_lower = recherche.lower()
        lignes = [l for l in lignes if recherche_lower in l["Entite"].lower() or recherche_lower in l["Categorie"].lower()]

    st.write(f"**{len(lignes)} entites presentes dans au moins 2 corpus differents** (les recoupements les plus interessants) :")

    for ligne in lignes[:200]:
        st.write(f"**{ligne['Entite']}** ({ligne['Categorie']}) — {ligne['Occurrences']} occurrences — Corpus : {ligne['Corpus']} — Zones : {ligne['Zones']}")

    if len(lignes) > 200:
        st.caption(f"Affichage limite aux 200 premiers resultats sur {len(lignes)}. Affinez votre recherche pour voir davantage.")

mode = st.sidebar.radio("Mode", ["Explorer un corpus", "Recoupement inter-textes", "Registre d'hypothèses"], key="mode_select")
if mode == "Registre d'hypothèses":
    try:
        from registre_page import afficher_registre
    except ImportError:
        st.warning("Module registre_page.py introuvable.")
    else:
        afficher_registre()
    st.stop()

if mode == "Recoupement inter-textes":
    afficher_recoupement()

else:
    corpus = None

    st.sidebar.header("Navigation par zone geographique")
    zone = st.sidebar.radio("Zone", list(ZONES.keys()), key="zone_select")

    if not ZONES[zone]:
        st.sidebar.info("Aucun corpus dans cette zone pour l'instant.")
    else:
        corpus = st.sidebar.radio("Corpus", ZONES[zone], key="corpus_select")

    if corpus is not None:
        afficher_fiche(corpus)

    if corpus is None:
        st.info("Choisissez une zone contenant au moins un corpus dans le menu a gauche.")

    elif corpus == "Tanakh":
        livre = st.selectbox("Livre", sorted(LIVRES_TANAKH.keys()), key="livre_select")
        dossier = LIVRES_TANAKH[livre]

        with open(f"{DATA_DIR}/{dossier}/{livre}.json", "r", encoding="utf-8") as f:
            data = json.load(f)

        nb_chapitres = len(data["text"])
        chapitre = st.number_input("Chapitre", min_value=1, max_value=nb_chapitres, value=1, key=f"chapitre_{livre}")

        versets = data["text"][chapitre - 1]
        liste_versets = [(i + 1, nettoyer(v)) for i, v in enumerate(versets)]
        afficher_analyse_avec_versets(liste_versets)
        notes_ch = []
        for i, v in enumerate(versets):
            for n in _separer_notes(v)[1]:
                t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", n)).strip()
                if t:
                    notes_ch.append((i + 1, t))
        if notes_ch:
            with st.expander(f"Notes de la traduction JPS ({len(notes_ch)}) - exclues de l'analyse"):
                for num, t in notes_ch:
                    st.markdown(f"Ligne {num} : {t}")

    elif corpus == "Coran":
        versets_coran = charger_coran()
        chapitres_disponibles = sorted(set(v["chapter"] for v in versets_coran))
        chapitre = st.selectbox("Sourate (numero)", chapitres_disponibles, key="sourate_select")

        versets_du_chapitre = [v for v in versets_coran if v["chapter"] == chapitre]
        liste_versets = [(v["verse"], nettoyer(v["text"])) for v in versets_du_chapitre]
        afficher_analyse_avec_versets(liste_versets)

    elif corpus == "Livre d'Enoch":
        chapitre = st.number_input("Chapitre", min_value=1, max_value=109, value=1, key="chapitre_enoch")
        numero_fichier = f"{chapitre:02d}"

        with open(f"{DATA_DIR}/enoch/Chapter_{numero_fichier}.json", "r", encoding="utf-8-sig") as f:
            data = json.load(f)

        texte_brut = data["text"]
        texte_sans_titres = re.sub(r"={2,}[^=]*={2,}", "", texte_brut)
        texte_sans_titres = re.sub(r"CHAPTER [IVXLC]+\.", "", texte_sans_titres)
        texte_sans_titres, gloses_ch = _retirer_gloses_charles(texte_sans_titres)
        paragraphes = [p for p in texte_sans_titres.split("\n\n") if p.strip()]
        liste_versets = [(i + 1, nettoyer(p)) for i, p in enumerate(paragraphes) if nettoyer(p)]
        afficher_analyse_avec_versets(liste_versets)
        if gloses_ch:
            with st.expander(f"Gloses de Charles retirees ({len(gloses_ch)}) - exclues de l'analyse"):
                for g in gloses_ch:
                    st.markdown("- " + g)

    elif corpus == "Rigveda (anglais)":
        numero_livre = st.selectbox("Livre (Mandala)", [f"{i:02d}" for i in range(1, 11)], key="livre_rigveda")

        with open(f"{DATA_DIR}/vedas/rigveda_anglais/Book_{numero_livre}.json", "r", encoding="utf-8") as f:
            data = json.load(f)

        hymnes = data["hymns"]
        titres_hymnes = [h["title"] for h in hymnes]
        titre_choisi = st.selectbox("Hymne", titres_hymnes, key="hymne_rigveda")

        hymne = next(h for h in hymnes if h["title"] == titre_choisi)
        strophes = [s for s in hymne["text"].split("p: ") if s.strip()]
        liste_versets = [(i + 1, nettoyer(s)) for i, s in enumerate(strophes) if nettoyer(s)]
        afficher_analyse_avec_versets(liste_versets)

    elif corpus == "Samaveda (anglais)":
        numero_livre = st.selectbox("Livre", [f"{i:02d}" for i in range(1, 16)], key="livre_samaveda")

        with open(f"{DATA_DIR}/vedas/samaveda_anglais/Book_{numero_livre}.json", "r", encoding="utf-8") as f:
            data = json.load(f)

        entrees = data["data"]
        titres_entrees = [f"{e['chapter']} - {e['title']}" for e in entrees]
        titre_choisi = st.selectbox("Chapitre / Decade", titres_entrees, key="chapitre_samaveda")

        index_choisi = titres_entrees.index(titre_choisi)
        entree = entrees[index_choisi]
        strophes = [s for s in entree["content"].split("p:") if s.strip()]
        liste_versets = [(i + 1, nettoyer(s)) for i, s in enumerate(strophes) if nettoyer(s)]
        afficher_analyse_avec_versets(liste_versets)

    elif corpus == "Apocalypse d'Esdras":
        with open(DATA_DIR + "/2esdras_complete.json", "r", encoding="utf-8") as f:
            data = json.load(f)

        chapitres_esdras = data["chapters"]
        titres_chapitres = [f"Chapitre {c['chapter']}" for c in chapitres_esdras]
        titre_choisi = st.selectbox("Chapitre", titres_chapitres, key="chapitre_esdras")

        index_choisi = titres_chapitres.index(titre_choisi)
        chapitre_data = chapitres_esdras[index_choisi]
        liste_versets = [(v["verse"], nettoyer(v["text"])) for v in chapitre_data["verses"]]
        afficher_analyse_avec_versets(liste_versets)

    elif corpus == "Epopee de Gilgamesh":
        with open(DATA_DIR + "/gilgamesh_complete.json", "r", encoding="utf-8") as f:
            data = json.load(f)

        tablettes_gilgamesh = data["tablets"]
        titres_tablettes = [f"Tablette {t['tablet']} - {t['title']}" for t in tablettes_gilgamesh]
        titre_choisi = st.selectbox("Tablette", titres_tablettes, key="tablette_gilgamesh")

        index_choisi = titres_tablettes.index(titre_choisi)
        tablette_data = tablettes_gilgamesh[index_choisi]
        corps_g, notes_g, titres_g = _separer_gilgamesh(tablette_data["text"])
        texte_complet = nettoyer(corps_g)
        afficher_analyse_globale(texte_complet)
        if notes_g:
            with st.expander(f"Notes de l'editeur ({len(notes_g)}) - exclues de l'analyse"):
                for nt in notes_g:
                    st.markdown(nt)

    elif corpus == "Evangile de Thomas":
        with open(DATA_DIR + "/thomas_complete.json", "r", encoding="utf-8") as f:
            data = json.load(f)

        logia = data["sayings"]
        groupes = [f"Logia {i}-{min(i + 9, len(logia))}" for i in range(1, len(logia) + 1, 10)]
        groupe_choisi = st.selectbox("Groupe de logia", groupes, key="groupe_thomas")

        index_groupe = groupes.index(groupe_choisi)
        debut = index_groupe * 10
        logia_du_groupe = logia[debut:debut + 10]
        liste_versets = [(s["saying"], nettoyer(s["text"])) for s in logia_du_groupe]
        afficher_analyse_avec_versets(liste_versets)

    elif corpus == "Avesta":
        with open(DATA_DIR + "/avesta_complete.json", "r", encoding="utf-8") as f:
            data = json.load(f)

        st.warning("Texte issu d'un OCR de scans du 19e siecle. Chaque section commence par une introduction ou un resume redige par le traducteur, et les notes de bas de page sont melangees au texte : les entites detectees melent donc texte avestique et commentaire. Decoupage approximatif (a une page pres).")

        partie = st.selectbox("Partie", _parties_avesta(), key="partie_avesta")
        if partie == "Vendidad":
            sections = data["vendidad"]
            titres = [f"Fargard {x['fargard']}" for x in sections]
        elif partie == "Yashts":
            sections = data["yashts"]
            titres = [f"Yasht {x['yasht_numero']} - {x['yasht_nom'].title()}" for x in sections]
        else:
            sections = data["yasna"]
            titres = [f"Bloc {i} (en-tete Yasna {x['yasna_entete_courante']})" for i, x in enumerate(sections, start=1)]

        if partie == "Vendidad":
            try:
                vend = charger_vendidad()
            except Exception:
                vend = None
        else:
            vend = None
        if vend is not None:
            st.info("Vendidad : traduction de James Darmesteter (1880, Sacred Books of the East vol. 4), refaite depuis l'edition HTML. Les resumes du traducteur et ses notes de bas de page sont dans des volets a part, exclus de l'analyse.")
            fgs = vend["fargards"]
            titres_v = [f"Fargard {x['fargard']}" for x in fgs]
            choix = st.selectbox("Fargard", titres_v, key="fargard_vendidad")
            fg = fgs[titres_v.index(choix)]
            liste_versets = [(_etiquette_verset(p), nettoyer(p["text"])) for p in fg["paragraphs"] if p["kind"] == "texte"]
            afficher_analyse_avec_versets(liste_versets)
            intro = [p["text"] for p in fg["paragraphs"] if p["kind"] != "texte"]
            if intro:
                with st.expander(f"Resume du traducteur ({len(intro)}) - exclu de l'analyse"):
                    for t in intro:
                        st.markdown(t)
            if fg["notes"]:
                with st.expander(f"Notes de Darmesteter ({len(fg['notes'])}) - exclues de l'analyse"):
                    for nt in fg["notes"]:
                        st.markdown(f"{nt['ref']} {nt['text']}")
        elif partie in PARTIES_MILLS and _mills_dispo():
            secs = [x for x in charger_mills()["sections"] if x["groupe"] == partie]
            st.info("Traduction de L. H. Mills (1887, Sacred Books of the East vol. 31). Attention : Mills met entre parentheses ses propres ajouts d'interpretation, qui restent dans le texte analyse. Ses introductions et resumes, les indications de locuteurs et ses notes de bas de page sont dans des volets a part, exclus de l'analyse.")
            titres_m = [x["titre"] for x in secs]
            choix_m = st.selectbox("Section", titres_m, key=f"mills_{partie}")
            sec_m = secs[titres_m.index(choix_m)]
            liste_versets = [(_etiquette_mills(p), nettoyer(p["text"])) for p in sec_m["paragraphs"] if p["kind"] == "texte"]
            afficher_analyse_avec_versets(liste_versets)
            intro_m = [p["text"] for p in sec_m["paragraphs"] if p["kind"] == "intro_traducteur"]
            if intro_m:
                with st.expander(f"Introduction et resume de Mills ({len(intro_m)}) - exclus de l'analyse"):
                    for t in intro_m:
                        st.markdown(t)
            indic = [p["text"] for p in sec_m["paragraphs"] if p["kind"] == "indication"]
            if indic:
                with st.expander(f"Indications de locuteurs et sous-titres ({len(indic)}) - exclues de l'analyse"):
                    for t in indic:
                        st.markdown(f"- {t}")
            if sec_m["notes"]:
                with st.expander(f"Notes de Mills ({len(sec_m['notes'])}) - exclues de l'analyse"):
                    for nt in sec_m["notes"]:
                        st.markdown(f"{nt['ref']} {nt['text']}")
        elif partie == "Sirozahs" and _sn_dispo():
            sz = charger_sn()["sirozahs"]
            st.info("Sirozahs : traduction de James Darmesteter (1883, Sacred Books of the East vol. 23). Deux litanies de 30 jours. Le titre du jour 6 du Sirozah I manque dans l'edition et a ete restitue (Khordad). Les notes de bas de page sont dans un volet a part, exclues de l'analyse.")
            titres_s = [s["titre"] for s in sz]
            choix_s = st.selectbox("Sirozah", titres_s, key="sirozah_darmesteter")
            s_data = sz[titres_s.index(choix_s)]
            liste_versets = [(f"{j['n']} {j['nom']}", nettoyer(j["text"])) for j in s_data["jours"] if j["text"]]
            afficher_analyse_avec_versets(liste_versets)
            if s_data["notes"]:
                with st.expander(f"Notes de Darmesteter ({len(s_data['notes'])}) - exclues de l'analyse"):
                    for nt in s_data["notes"]:
                        st.markdown(f"{nt['ref']} {nt['text']}")
        elif partie == "Nyayishes" and _sn_dispo():
            ny = charger_sn()["nyayis"]
            st.info("Nyayishes : traduction de James Darmesteter (1883, Sacred Books of the East vol. 23). Les '. . . .' sont des abreviations de Darmesteter pour des formules repetees ; les crochets sont de lui. L'introduction generale et les notes de bas de page sont dans des volets a part, exclues de l'analyse.")
            titres_n = [y["titre"] for y in ny]
            choix_n = st.selectbox("Nyayis", titres_n, key="nyayis_darmesteter")
            y_data = ny[titres_n.index(choix_n)]
            liste_versets, dernier, suite = [], 0, 0
            for p in y_data["paragraphs"]:
                if p["kind"] != "texte":
                    continue
                if p.get("n"):
                    dernier, suite = p["n"], 0
                    etiquette = str(dernier)
                else:
                    suite += 1
                    etiquette = f"{dernier}.{suite}" if dernier else f"0.{suite}"
                liste_versets.append((etiquette, nettoyer(p["text"])))
            afficher_analyse_avec_versets(liste_versets)
            intro_n = [p["text"] for p in y_data["paragraphs"] if p["kind"] == "intro_traducteur"]
            if intro_n:
                with st.expander(f"Introduction du traducteur ({len(intro_n)}) - exclue de l'analyse"):
                    for t in intro_n:
                        st.markdown(t)
            if y_data["notes"]:
                with st.expander(f"Notes de Darmesteter ({len(y_data['notes'])}) - exclues de l'analyse"):
                    for nt in y_data["notes"]:
                        st.markdown(f"{nt['ref']} {nt['text']}")
        elif partie == "Yashts" and _yashts_dispo():
            ya = charger_yashts()["yashts"]
            st.info("Yashts : traduction de James Darmesteter (1883, Sacred Books of the East vol. 23), refaite depuis l'edition HTML. Les resumes du traducteur et ses notes de bas de page sont dans des volets a part, exclus de l'analyse. Les formules d'ouverture sont gardees (etiquette 'formule'). Sirozahs et Nyayishes : voir leurs parties (les Gahs sont dans Mills).")
            titres_y = [f"{y['titre']}" for y in ya]
            choix_y = st.selectbox("Yasht", titres_y, key="yasht_darmesteter")
            y = ya[titres_y.index(choix_y)]
            liste_versets = []
            for p in y["paragraphs"]:
                if p["kind"] == "texte":
                    liste_versets.append((_etiquette_verset(p), nettoyer(p["text"])))
                elif p["kind"] == "formule":
                    liste_versets.append(("formule", nettoyer(p["text"])))
            afficher_analyse_avec_versets(liste_versets)
            intro_y = [p["text"] for p in y["paragraphs"] if p["kind"] == "intro_traducteur"]
            if intro_y:
                with st.expander(f"Resume du traducteur ({len(intro_y)}) - exclu de l'analyse"):
                    for t in intro_y:
                        st.markdown(t)
            if y["notes"]:
                with st.expander(f"Notes de Darmesteter ({len(y['notes'])}) - exclues de l'analyse"):
                    for nt in y["notes"]:
                        st.markdown(f"{nt['ref']} {nt['text']}")
        else:
            titre_choisi = st.selectbox("Section", titres, key=f"section_avesta_{partie}")
            section_data = sections[titres.index(titre_choisi)]
            afficher_analyse_globale(nettoyer(section_data["text"]))

    elif corpus == "Testaments des 12 Patriarches":
        with open(DATA_DIR + "/testaments_12_patriarches_complete.json", "r", encoding="utf-8") as f:
            data = json.load(f)

        st.info("Traduction anglaise du 19e siecle (Ante-Nicene Fathers, vol. VIII). La datation de ce texte et la presence d'interpolations chretiennes sont debattues parmi les chercheurs. Les notes critiques du traducteur ont ete retirees.")

        testaments = data["testaments"]
        titres = [t["title"] for t in testaments]
        titre_choisi = st.selectbox("Testament", titres, key="testament_patriarche")
        testament_data = testaments[titres.index(titre_choisi)]
        liste_versets = [(c["chapter"], nettoyer(c["text"])) for c in testament_data["chapters"]]
        afficher_analyse_avec_versets(liste_versets)

    elif corpus == "Apocalypse de Baruch":
        with open(DATA_DIR + "/baruch_complete.json", "r", encoding="utf-8") as f:
            data = json.load(f)

        st.info("2 Baruch : traduction de R. H. Charles (1913), texte propre du Wesley Center (NNU), sans notes, 85 chapitres (la page source s'arrete a 85:2 : les chapitres 86-87 manquent). Les crochets sont ceux de Charles (interpolations supposees). 3 Baruch : traduction de H. M. Hughes (1913) issue d'un OCR ; le commentaire des editeurs a ete retire par heuristique, quelques fragments peuvent rester.")

        livres = data["livres"]
        titres = [l["title"] for l in livres]
        titre_choisi = st.selectbox("Livre", titres, key="baruch_livre")
        livre_data = livres[titres.index(titre_choisi)]
        liste_versets = [(str(c["chapter"]), nettoyer(c["text"])) for c in livre_data["chapters"]]
        afficher_analyse_avec_versets(liste_versets)

    elif corpus == "Upanishads":
        st.info("Traductions anglaises de Max Muller (Sacred Books of the East, 1879 et 1884). Six textes viennent de Wikisource, cinq (Kaushitaki, Taittiriya, Brihadaranyaka, Svetasvatara, Maitrayana) d'un OCR dont les signes diacritiques sont abimes. Les notes de bas de page de Muller sont dans les fichiers, separees du texte. Les Upanishads ne sont pas tous presents : voir le depot de donnees.")

        upanishads = charger_upanishads()
        noms = [n for n, _ in upanishads]
        nom_choisi = st.selectbox("Upanishad", noms, key="upanishad_choisie")
        paras = dict(upanishads)[nom_choisi]
        liste_versets = [(i + 1, p) for i, p in enumerate(paras)]
        afficher_analyse_avec_versets(liste_versets)
        com_u, notes_u = extras_upanishad(nom_choisi)
        if com_u:
            with st.expander(f"Commentaire de Muller repere dans le texte ({len(com_u)}) - exclu de l'analyse"):
                for t in com_u:
                    st.markdown(t)
        if notes_u:
            with st.expander(f"Notes de bas de page de Muller ({len(notes_u)}) - exclues de l'analyse"):
                for t in notes_u:
                    st.markdown("- " + t)
        st.caption("Le reperage du commentaire est prudent (mots-cles et position) : du commentaire non detecte peut rester dans le texte, surtout dans les cinq textes issus d'un OCR.")


    elif corpus == "Enuma Elish":
        data = charger_enuma()
        st.info("Traduction anglaise ancienne (British Museum, 1921, domaine public), tres lacunaire. Seuls les vers numerotes sont analyses ; les resumes de l'editeur moderne, les lacunes signalees et les notes sont affiches a part. Les crochets [ ] sont des restitutions.")

        tablettes = data["tablets"]
        titres = [t["title"] for t in tablettes]
        titre_choisi = st.selectbox("Tablette", titres, key="enuma_tablette")
        tab = tablettes[titres.index(titre_choisi)]
        hors_texte = [l["text"] for l in tab["lines"] if "n" not in l and l.get("kind") != "titre"]
        notes = list(tab.get("notes", [])) + [n for l in tab["lines"] for n in l.get("notes", [])]
        if hors_texte or notes:
            with st.expander("Lacunes, resumes de l'editeur et notes (hors texte antique)"):
                for h in hors_texte:
                    st.markdown("- " + h)
                for n in notes:
                    st.markdown("- *note :* " + n)
        liste_versets = [(str(l["n"]), nettoyer(l["text"])) for l in tab["lines"] if "n" in l]
        afficher_analyse_avec_versets(liste_versets)


    elif corpus == "Atrahasis":
        data = charger_atrahasis()
        st.info("Fragments d'Atrahasis dans la traduction anglaise de A. T. Clay (1922, domaine public), tres incomplets et depasses. Les traductions modernes completes sont sous droit d'auteur et ne sont pas incluses. Texte issu d'un OCR ; les points de suspension marquent les lacunes, les crochets [ ] des restitutions. Les notes de Clay sont exclues.")

        sections = data["sections"]
        titres = [f"{sec['id']} - {sec['title']}" for sec in sections]
        titre_choisi = st.selectbox("Version", titres, key="atrahasis_section")
        sec = sections[titres.index(titre_choisi)]
        colophon = [e["text"] for e in sec["entries"] if e.get("kind") == "colophon"]
        if colophon:
            with st.expander("Colophon (mentions de scribe, hors texte)"):
                for c in colophon:
                    st.markdown("- " + c)
        liste_versets = [(str(i + 1), nettoyer(e["text"])) for i, e in enumerate(vers_atrahasis(sec))]
        afficher_analyse_avec_versets(liste_versets)


    elif corpus == "Edda poetique":
        data = charger_edda()
        st.info("Traduction anglaise de H. A. Bellows (1923, domaine public) d'apres le Codex Regius. Les traductions modernes sont sous droit d'auteur et ne sont pas incluses. Les introductions et notes de Bellows sont exclues ; les passages en prose sont ceux du compilateur medieval. Les parentheses sont des interpolations signalees, '. . . .' des lacunes du manuscrit.")

        poemes = data["poems"]
        titres = [f"{p['group']} - {p['id']}" for p in poemes]
        titre_choisi = st.selectbox("Poeme", titres, key="edda_poeme")
        poeme = poemes[titres.index(titre_choisi)]
        liste_versets = []
        for k, i in enumerate(items_edda(poeme), 1):
            if i["kind"] == "stanza":
                etiquette = str(i["n"])
            elif i["kind"] == "locuteur":
                etiquette = f"voix {k}"
            elif i["kind"] == "prose":
                etiquette = f"prose {k}"
            else:
                etiquette = f"strophe {k}"
            liste_versets.append((etiquette, nettoyer(i["text"])))
        afficher_analyse_avec_versets(liste_versets)


    elif corpus == "Popol Vuh":
        data = charger_popol()
        st.info("Traduction francaise de Brasseur de Bourbourg (1861, domaine public), faite sur le texte quiche. Elle est litterale mais critiquee par les specialistes, et issue d'un OCR : erreurs possibles. Le texte quiche, les notes et les commentaires de Brasseur sont exclus ; les parentheses sont des ajouts du traducteur. Les traductions modernes sont sous droit d'auteur et ne sont pas incluses. Le texte est en francais : les analyses automatiques utilisent le modele francais fr_core_news_sm (a installer separement). Seules les entites des categories du depot (patterns_religieux.jsonl) sont affichees, et les noms quiches peuvent rester non reconnus.")

        chapitres = chapitres_popol(data)
        noms = [n for n, _ in chapitres]
        nom_choisi = st.selectbox("Chapitre", noms, key="popol_chapitre")
        st.session_state["langue_nlp"] = "fr"
        if charger_nlp_fr() is None:
            st.warning("Modele francais fr_core_news_sm non installe : l'analyse retombe sur le modele anglais. Installation : python -m spacy download fr_core_news_sm")
        paras = dict(chapitres)[nom_choisi]
        liste_versets = [(str(i + 1), nettoyer(p)) for i, p in enumerate(paras)]
        afficher_analyse_avec_versets(liste_versets)
        with st.expander("Graphe des personnages (proximite dans le texte)"):
            try:
                from graphe_personnages import afficher_graphe_popol
            except ImportError:
                st.warning("Module graphe_personnages.py introuvable.")
            else:
                _fr = _nlp_langue("fr")
                afficher_graphe_popol(chapitres, nettoyer, _fr)


    elif corpus == "Septante (Brenton)":
        data = charger_septante()
        st.info("Traduction anglaise de L. C. L. Brenton (1851, domaine public) de la Septante, version grecque de la Bible hebraique faite a Alexandrie, apocryphes compris. Les traductions modernes sont sous droit d'auteur et ne sont pas incluses. Les mots en italique de Brenton, les notes et les renvois sont retires. Les psaumes suivent la numerotation de la Septante, differente de l'hebreu.")

        livres = data["books"]
        titres = [f"{l['group']} - {l['title']}" for l in livres]
        titre_choisi = st.selectbox("Livre", titres, key="septante_livre")
        livre = livres[titres.index(titre_choisi)]
        chapitres = livre["chapters"]
        numeros = [str(c["chapter"]) for c in chapitres]
        num_choisi = st.selectbox("Chapitre", numeros, key=f"septante_chapitre_{livre['code']}")
        chap = chapitres[numeros.index(num_choisi)]
        liste_versets = [(v["v"], nettoyer(v["text"])) for v in chap["verses"]]
        afficher_analyse_avec_versets(liste_versets)


    elif corpus == "Pistis Sophia":
        data = charger_pistis()
        st.info("Traduction anglaise litterale du copte par George Horner (1924, domaine public), codex Askew, quatre Documents. Les mots entre parentheses sont des ajouts ou variantes du traducteur. L'introduction de Legge, les index et les notes de l'editeur (lacunes, ornements) sont exclus ; les numeros de feuillets du manuscrit sont indiques entre parentheses (f. 12b). Le texte n'a pas de chapitres : il est decoupe en paragraphes. Les passages en copte translitteres (noms magiques) peuvent perturber l'analyse automatique.")

        docs = data["documents"]
        titres = [f"{d['title']} - {d['subtitle']}" if d["subtitle"] else d["title"] for d in docs]
        titre_choisi = st.selectbox("Document", titres, key="pistis_document")
        doc = docs[titres.index(titre_choisi)]
        liste_versets = [(etiquette_pistis(p), nettoyer(p["text"])) for p in doc["paragraphs"] if p["kind"] == "texte"]
        afficher_analyse_avec_versets(liste_versets)


    elif corpus == "Huarochiri (Avila)":
        data = charger_huarochiri()
        st.warning("Ce n'est PAS le manuscrit quechua de Huarochiri : ses traductions modernes sont sous droit d'auteur et ne sont pas incluses. Il s'agit du recit de Francisco de Avila, pretre espagnol (1608), traduit par Clements Markham (1873, domaine public). Il rapporte des mythes de la region (Coniraya, Pariacaca, Huathiacuri, deluge du lama) mais les entremele de ses propres refutations theologiques. Par defaut seuls les recits sont affiches ; les commentaires d'Avila sont facultatifs, car ils ne sont pas la source. Les pages indiquees sont celles du paragraphe d'origine dans l'edition de 1873. Quelques fautes de transcription restent possibles.")

        chapitres = data["chapters"]
        titres = [f"Chapitre {c['roman']}" for c in chapitres]
        titre_choisi = st.selectbox("Chapitre", titres, key="huarochiri_chapitre")
        chap = chapitres[titres.index(titre_choisi)]
        if chap["summary"]:
            st.caption(chap["summary"])
        avec_comm = st.checkbox("Inclure les commentaires d'Avila", value=False, key="huarochiri_comm")
        liste_versets = []
        for p in chap["paragraphs"]:
            if p["kind"] == "texte":
                liste_versets.append((f"{p['n']} (p. {p['pages']})", nettoyer(p["text"])))
            elif p["kind"] == "commentaire_avila" and avec_comm:
                liste_versets.append((f"{p['n']} (p. {p['pages']}, commentaire d'Avila)", nettoyer(p["text"])))
        if liste_versets:
            afficher_analyse_avec_versets(liste_versets)
        else:
            st.info("Ce chapitre ne contient pas de recit (seulement des commentaires ou des notes d'edition).")


    elif corpus == "Mythologie maorie (Grey)":
        data = charger_grey()
        st.warning("Version anglaise de George Grey (1855, domaine public), PAS les recits maoris d'origine. Grey a compile des manuscrits maoris (surtout ceux de Te Rangikaheke, qu'il n'a pas credite) avec des modifications, des fusions et des omissions, et l'a adaptee a un public victorien ; certaines de ses notes signalent des passages raccourcis. Les specialistes la jugent peu representative d'une region ou d'une tribu precise. Les notes de Grey sont dans un volet a part ; la preface et l'appendice musical (gammes grecques) sont exclus.")

        legendes = data["legends"]
        titres = [f"{lg['id']}. {lg['title']}" for lg in legendes]
        titre_choisi = st.selectbox("Legende", titres, key="grey_legende")
        lg = legendes[titres.index(titre_choisi)]
        if lg["subtitle"]:
            st.caption(lg["subtitle"])
        liste_versets = []
        for p in lg["paragraphs"]:
            if p["kind"] == "chant":
                liste_versets.append((f"{p['n']} (chant, p. {p['pages']})", nettoyer(p["text"])))
            else:
                liste_versets.append((f"{p['n']} (p. {p['pages']})", nettoyer(p["text"])))
        afficher_analyse_avec_versets(liste_versets)
        if lg["notes"]:
            with st.expander(f"Notes de Grey ({len(lg['notes'])})"):
                for nt in lg["notes"]:
                    st.markdown(f"p. {nt['page']} : {nt['text']}")
