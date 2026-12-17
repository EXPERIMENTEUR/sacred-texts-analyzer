# -*- coding: ascii -*-
import ast, io, json, os, re, sys
import spacy

DATA = r"C:\Users\33652\sacred-texts-json"
NOMS = {"nettoyer", "_separer_notes", "_separer_gilgamesh", "_RX_I", "_RX_TITRE_GILG"}

def charger_fonctions():
    src = io.open("app.py", encoding="utf-8-sig").read()
    arbre = ast.parse(src)
    ns = {"re": re, "json": json, "os": os}
    for n in arbre.body:
        nom = None
        if isinstance(n, ast.FunctionDef):
            nom = n.name
        elif isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name):
            nom = n.targets[0].id
        if nom in NOMS:
            exec(compile(ast.Module([n], []), "app.py", "exec"), ns)
    manque = [x for x in NOMS if x not in ns]
    if manque:
        sys.exit("Introuvable dans app.py : " + ", ".join(manque))
    return ns

def main():
    ns = charger_fonctions()
    sys.path.insert(0, os.getcwd())
    import graphe_personnages as gp
    nlp = spacy.load("en_core_web_sm")
    ruler = nlp.add_pipe("entity_ruler", before="ner")
    ruler.from_disk(os.path.join(DATA, "patterns_religieux.jsonl"))
    with io.open(os.path.join(DATA, "gilgamesh_complete.json"), encoding="utf-8-sig") as f:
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
    del aretes
    lignes = []
    for cle, n in sorted(noeuds.items(), key=lambda kv: kv[1]["nom"].lower()):
        lignes.append("%s\t%s\t%s" % (n["nom"], n["cat"], n["mentions"]))
    with io.open("h002_noeuds.txt", "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lignes) + "\n")
    print("Blocs : %d, noeuds : %d" % (len(textes), len(noeuds)))
    rx = re.compile(r"enk|gilg|engi", re.I)
    for l in lignes:
        if rx.search(l.split("\t")[0]):
            print(l.encode("ascii", "backslashreplace").decode("ascii"))

if __name__ == "__main__":
    main()
