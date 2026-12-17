# -*- coding: ascii -*-
import io, json, os, re, sys
import spacy
import test_h002 as t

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
    liens = {}
    for (a, b), unites in aretes.items():
        if ek in (a, b):
            autre = b if a == ek else a
            liens[noms[autre]] = len(unites)
    classes = sorted(liens.items(), key=lambda kv: (-kv[1], kv[0]))
    wg = liens.get("Gilgamish", 0)
    autres = [w for n, w in liens.items() if n != "Gilgamish"]
    wmax = max(autres) if autres else 0
    ex = [n for n, w in liens.items() if n != "Gilgamish" and w == wmax]
    if wmax > wg:
        verdict = "REFUTEE"
    elif wg == 0:
        verdict = "AUCUN LIEN"
    elif wmax == wg:
        verdict = "EGALITE : non refutee"
    else:
        verdict = "CORROBOREE"
    lignes = ["H002 - blocs : %d, noeuds : %d" % (len(textes), len(noeuds)),
              "Liens d'Enkidu (poids = blocs communs) :"]
    for n, w in classes:
        lignes.append("  %s : %d" % (n, w))
    lignes.append("Poids Enkidu-Gilgamish : %d ; meilleur autre : %d (%s)" % (wg, wmax, ", ".join(ex)))
    lignes.append("Verdict : " + verdict)
    with io.open("h002_rapport.txt", "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lignes) + "\n")
    print("\n".join(lignes).encode("ascii", "backslashreplace").decode("ascii"))

if __name__ == "__main__":
    main()
