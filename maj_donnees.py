# -*- coding: ascii -*-
"""Mise a jour automatique du clone des donnees (Streamlit Cloud), sans redemarrage.
Toutes les INTERVALLE secondes au plus, compare le commit distant au commit local ; s'il differe, met a jour le clone
et vide les caches de Streamlit. Ne modifie jamais un depot hors du dossier temporaire (protege le depot de travail local)."""
import os, subprocess, tempfile, threading, time

INTERVALLE = 300
_ETAT = {"verif": 0.0}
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


def actualiser(dossier, intervalle=INTERVALLE):
    """Retourne le commit court des donnees, apres verification eventuelle."""
    if not _modifiable(dossier) or time.time() - _ETAT["verif"] < intervalle:
        return version(dossier)
    with _VERROU:
        if time.time() - _ETAT["verif"] < intervalle:
            return version(dossier)
        _ETAT["verif"] = time.time()
        try:
            distant = _git(dossier, "ls-remote", "origin", "HEAD", delai=30).split()[0]
            local = _git(dossier, "rev-parse", "HEAD", delai=10)
            if distant != local:
                _git(dossier, "fetch", "--depth", "1", "origin", "HEAD", delai=120)
                _git(dossier, "reset", "--hard", "FETCH_HEAD", delai=60)
                _vider_caches()
        except Exception:
            pass
    return version(dossier)


if __name__ == "__main__":
    import shutil
    url = "https://github.com/EXPERIMENTEUR/sacred-texts-json-v2.git"
    d = tempfile.mkdtemp(prefix="test-maj-")
    try:
        subprocess.run(["git", "clone", "--depth", "2", url, d], check=True, capture_output=True, timeout=600)
        nouveau = _git(d, "rev-parse", "--short", "HEAD")
        _git(d, "reset", "--hard", "HEAD~1")
        ancien = _git(d, "rev-parse", "--short", "HEAD")
        apres = actualiser(d, intervalle=0)
        print("commit distant %s ; clone ramene a %s ; apres actualiser : %s" % (nouveau, ancien, apres))
        print("TEST REUSSI" if apres == nouveau and ancien != nouveau else "TEST ECHOUE")
    finally:
        shutil.rmtree(d, onexc=lambda f, p, e: (os.chmod(p, 0o700), f(p)))
