# -*- coding: ascii -*-
import io, json, os, re, sys
import numpy as np
import spacy
import test_h002 as t

N = 100000
GRAINE = 12345

def stats_paire(pe, pg, tid, m_t, rng, n):
    ne = np.bincount(tid, weights=pe.astype(float), minlength=len(m_t)).astype(int)
    ng = np.bincount(tid, weights=pg.astype(float), minlength=len(m_t)).astype(int)
    obs = int(np.sum(pe & pg))
    tirages = np.zeros(n, dtype=np.int64)
    for j in range(len(m_t)):
        if ne[j] > 0 and ng[j] > 0:
            tirages += rng.hypergeometric(int(ne[j]), int(m_t[j] - ne[j]), int(ng[j]), size=n)
    attendu = float(np.sum(ne * ng / m_t))
    k = int(np.sum(tirages >= obs))
    return obs, attendu, (k + 1) / (n + 1)

def criblage(pres, tid, m_t, n):
    rng = np.random.default_rng(GRAINE)
    noms = sorted(k for k, v in pres.items() if v.sum() >= 5)
    res = []
    for a in range(len(noms)):
        for b in range(a + 1, len(noms)):
            obs, att, p = stats_paire(pres[noms[a]], pres[noms[b]], tid, m_t, rng, n)
            res.append([noms[a], noms[b], obs, att, p])
    ps = np.array([r[4] for r in res])
    ordre = np.argsort(ps)
    m = len(ps)
    q = np.empty(m)
    prev = 1.0
    for rang in range(m - 1, -1, -1):
        i = ordre[rang]
        prev = min(prev, ps[i] * m / (rang + 1))
        q[i] = prev
    for i, r in enumerate(res):
        r.append(float(q[i]))
    return res

def lignes_cribl(res):
    sig = sorted([r for r in res if r[5] < 0.05], key=lambda r: r[4])
    out = ["  paires testees : %d ; q < 0,05 : %d" % (len(res), len(sig))]
    for r in sig:
        out.append("  %s - %s : T=%d, attendu=%.2f, p=%.5f, q=%.5f" % (r[0], r[1], r[2], r[3], r[4], r[5]))
    return out

def main():
    ns = t.charger_fonctions()
    import graphe_personnages as gp
    nlp = spacy.load("en_core_web_sm")
    ruler = nlp.add_pipe("entity_ruler", before="ner")
    ruler.from_disk(os.path.join(t.DATA, "patterns_religieux.jsonl"))
    with io.open(os.path.join(t.DATA, "gilgamesh_complete.json"), encoding="utf-8-sig") as f:
        data = json.load(f)
    textes, ids = [], []
    for tab in data["tablets"]:
        corps = ns["nettoyer"](ns["_separer_gilgamesh"](tab["text"])[0])
        phrases = [p for p in re.split(r"(?<=[.!?])\s+", corps) if p.strip()]
        for i in range(0, len(phrases), 3):
            textes.append(" ".join(phrases[i:i + 3]))
            ids.append("T%s-%d" % (tab["tablet"], i // 3 + 1))
    cats = tuple(gp.CATEGORIES_GRAPHE.keys())
    noeuds, aretes = gp.construire(tuple(textes), tuple(ids), nlp, cats)
    noms = {k: n["nom"] for k, n in noeuds.items()}
    ek = [k for k, v in noms.items() if v == "Enkidu"]
    gk = [k for k, v in noms.items() if v == "Gilgamish"]
    if len(ek) != 1 or len(gk) != 1:
        sys.exit("Noeuds Enkidu/Gilgamish introuvables ou multiples")
    ek, gk = ek[0], gk[0]
    pres_cle = {}
    for i, doc in enumerate(nlp.pipe(textes)):
        for e in doc.ents:
            if e.label_ in cats:
                pres_cle.setdefault(gp._cle(e.text), np.zeros(len(ids), dtype=bool))[i] = True
    def presence(k):
        v = pres_cle.get(k, np.zeros(len(ids), dtype=bool))
        if int(v.sum()) != int(noeuds[k]["paragraphes"]):
            sys.exit("Coherence : presence incoherente pour " + noms[k])
        return v
    labels = [i.rsplit("-", 1)[0] for i in ids]
    ordre = list(dict.fromkeys(labels))
    tid = np.array([ordre.index(l) for l in labels])
    m_t = np.bincount(tid)
    pe, pg = presence(ek), presence(gk)
    arete = aretes.get(tuple(sorted((ek, gk))))
    if int(np.sum(pe & pg)) != 34 or (len(arete) if arete else 0) != 34:
        sys.exit("Coherence : T observe different de 34. Mesure suspendue.")
    rng = np.random.default_rng(GRAINE)
    obs, att, p = stats_paire(pe, pg, tid, m_t, rng, N)
    verdict = "CORROBOREE" if p < 0.01 else "REFUTEE"
    ne = np.bincount(tid, weights=pe.astype(float), minlength=len(m_t)).astype(int)
    ng = np.bincount(tid, weights=pg.astype(float), minlength=len(m_t)).astype(int)
    co = np.bincount(tid, weights=(pe & pg).astype(float), minlength=len(m_t)).astype(int)
    lignes = ["H005 - blocs : %d, noeuds : %d, tirages : %d, graine : %d" % (len(ids), len(noeuds), N, GRAINE),
              "Statistique principale (Enkidu - Gilgamish) :",
              "  T observe = %d ; T attendu (hasard) = %.3f ; rapport = %.2f" % (obs, att, obs / att),
              "  p = %.6f ; verdict : %s" % (p, verdict),
              "Detail par tablette (blocs, Enkidu, Gilgamish, communs observes) :"]
    for j in range(len(m_t)):
        lignes.append("  %s : %d, %d, %d, %d" % (ordre[j], m_t[j], ne[j], ng[j], co[j]))
    pres1 = {noms[k]: presence(k) for k in noeuds}
    res1 = criblage(pres1, tid, m_t, N)
    lignes.append("Controle 1 (descriptif, hors verdict) : paires de noeuds presents dans >= 5 blocs, Benjamini-Hochberg")
    lignes += lignes_cribl(res1)
    perm = np.random.default_rng(GRAINE).permutation(len(ids))
    res2 = criblage({n: v[perm] for n, v in pres1.items()}, tid, m_t, N)
    lignes.append("Controle 2 (negatif) : ordre des blocs redistribue au hasard")
    lignes += lignes_cribl(res2)
    lignes.append("  plus petite valeur p : %.5f" % min(r[4] for r in res2))
    rng3 = np.random.default_rng(12346)
    pres3 = {n: v[rng3.permutation(len(ids))] for n, v in pres1.items()}
    res3 = criblage(pres3, tid, m_t, N)
    lignes.append("Controle 3 (negatif corrige, NON pre-enregistre) : presence de chaque nom redistribuee independamment sur tous les blocs, graine 12346")
    lignes += lignes_cribl(res3)
    lignes.append("  plus petite valeur p : %.5f" % min(r[4] for r in res3))
    with io.open("h005_rapport.txt", "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lignes) + "\n")
    print("\n".join(lignes).encode("ascii", "backslashreplace").decode("ascii"))

if __name__ == "__main__":
    main()
