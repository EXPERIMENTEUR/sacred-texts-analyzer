# -*- coding: ascii -*-
"""Mise a jour automatique des donnees (Streamlit Cloud), sans redemarrage et sans modifier un dossier en place.
Toutes les INTERVALLE secondes au plus, compare le commit distant a celui du dossier courant ; s'il differe, clone la
nouvelle version dans un NOUVEAU dossier (jamais modifie ensuite), verifie son contenu, puis bascule et vide les caches.
Ne touche jamais un depot hors du dossier temporaire (protege le depot de travail local)."""
import os, shutil, subprocess, tempfile, threading, time

INTERVALLE = 300
FICHIER_CLE = "patterns_religieux.jsonl"
_ETAT = {"verif": 0.0, "courant": None, "ancien": None}
_VERROU = threading.Lock()


def _git(dossier, *args, delai=60):
    r = subprocess.run(["git", "-C", dossier] + list(args), capture_output=True, text=True, timeout=delai)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[:200])
    return r.stdout.strip()


def _modifiable(dossier):
    d = os.path.abspath(dossier)
    t = os.path.abspath(tempfile.gettempdir())
    return d.startswith(t + os.sep) and os.path.isdir(os.path.join(d, ".git"))


def version(dossier):
    try:
        return _git(dossier, "rev-parse", "--short", "HEAD", delai=10)
    except Exception:
        return "inconnue"


def _vider_caches():
    try:
        import streamlit as st
        st.cache_data.clear()
        st.cache_resource.clear()
    except Exception:
        pass


def _nettoyer(dossier):
    shutil.rmtree(dossier, onexc=lambda f, p, e: (os.chmod(p, 0o700), f(p)))


def _basculer(base, courant, distant):
    url = _git(base, "remote", "get-url", "origin", delai=10)
    cible = base.rstrip("/\\") + "-" + distant[:7]
    if os.path.exists(cible):
        _nettoyer(cible)
    subprocess.run(["git", "clone", "--depth", "1", url, cible], check=True, capture_output=True, timeout=600)
    if not os.path.isfile(os.path.join(cible, FICHIER_CLE)):
        _nettoyer(cible)
        raise RuntimeError("clone incomplet")
    ancien = _ETAT["ancien"]
    _ETAT["ancien"], _ETAT["courant"] = courant, cible
    if ancien and ancien not in (base, courant, cible) and _modifiable(ancien):
        _nettoyer(ancien)
    _vider_caches()


def actualiser(base, intervalle=INTERVALLE):
    """Retourne (dossier de donnees a utiliser, commit court). Le dossier de base n'est jamais modifie."""
    if _ETAT["courant"] is None or not os.path.isdir(_ETAT["courant"]):
        _ETAT["courant"] = base
    courant = _ETAT["courant"]
    if not _modifiable(base) or time.time() - _ETAT["verif"] < intervalle:
        return courant, version(courant)
    with _VERROU:
        courant = _ETAT["courant"]
        if time.time() - _ETAT["verif"] < intervalle:
            return courant, version(courant)
        _ETAT["verif"] = time.time()
        try:
            distant = _git(base, "ls-remote", "origin", "HEAD", delai=30).split()[0]
            if distant != _git(courant, "rev-parse", "HEAD", delai=10) or not os.path.isfile(os.path.join(courant, FICHIER_CLE)):
                _basculer(base, courant, distant)
        except Exception:
            pass
        return _ETAT["courant"], version(_ETAT["courant"])


if __name__ == "__main__":
    url = "https://github.com/EXPERIMENTEUR/sacred-texts-json-v2.git"
    base = os.path.join(tempfile.mkdtemp(prefix="test-maj-"), "donnees")
    try:
        subprocess.run(["git", "clone", "--depth", "2", url, base], check=True, capture_output=True, timeout=600)
        nouveau = _git(base, "rev-parse", "--short", "HEAD")
        _git(base, "reset", "--hard", "HEAD~1")
        ancien = _git(base, "rev-parse", "--short", "HEAD")
        dossier, apres = actualiser(base, intervalle=0)
        ok = apres == nouveau and ancien != nouveau and dossier != base and version(base) == ancien and os.path.isfile(os.path.join(dossier, FICHIER_CLE))
        print("distant %s ; base ramenee a %s ; apres actualiser : %s (dossier %s ; base intacte : %s)" % (nouveau, ancien, apres, os.path.basename(dossier), version(base)))
        print("TEST REUSSI" if ok else "TEST ECHOUE")
    finally:
        _nettoyer(os.path.dirname(base))
