"""Suite de validation complète pour l'ontologie JSK (25 classes).

Par défaut, ce script n'écrase PAS jsk_ontology.owl / jsk_ontology.ttl :
  - Il lit les fichiers générés, vérifie leur isomorphisme OWL/TTL et contrôle
    leur conformité avec build_ontology.py (source principale).
  - Options CLI :
      --rebuild           Régénère d'abord .owl et .ttl via build_ontology.py.
      --skip-source-check Ignore la comparaison avec build_ontology.py (ex.
                          après modification manuelle dans Protégé 5.x).
      --offline           Ignore la requête fédérée Wikidata SERVICE.

Contrôles exécutés :
  1. Cohérence structurelle (25 classes, 30 OP, 37 DP incl. dateFinIndispo et
     statutDateFin, 28 individus, 15 owl:sameAs + 1 skos:closeMatch, absence
     d'atomes SWRL non supportés par HermiT)
  2. Validation OWL 2 DL sous HermiT (consistance, 5 classes définies,
     contre-test d'inconsistance sur Match_1)
  3. Endpoint SPARQL 1.1 & statistiques dynamiques OWL-RL (zéro chiffre codé en dur)
  4. Synchronisation statutDisponibilite <-> IndisponibiliteActive
  5. Harmonisation Workbench UI (CQ1..CQ12) et exécution des 12 requêtes
  6. Tests des 7 limites temporelles distinctes + 4 contrôles limites (11/11)
     + distinction Confirmée / Estimée / Inconnue dans CQ5 et CQ6
  7. Exécution réelle de la requête fédérée Wikidata SERVICE (avec gestion réseau)
"""

import argparse
from collections import defaultdict
import csv
import io
import json
from pathlib import Path
import re
import sys
import tempfile

from fastapi.testclient import TestClient
import owlready2
import owlrl
from rdflib import Graph, Literal, Namespace, OWL, RDF, RDFS, SKOS, URIRef, XSD

SPARQL_DIR = Path(__file__).resolve().parent
ONTOLOGY_DIR = SPARQL_DIR.parent / "ontology"
BASE_URI = "http://www.ummto.dz/ontologies/2026/jsk-football"
JSK = Namespace(f"{BASE_URI}#")
SWRL_IMP = URIRef("http://www.w3.org/2003/11/swrl#Imp")

sys.path.insert(0, str(ONTOLOGY_DIR))
sys.path.insert(0, str(SPARQL_DIR))

import build_ontology  # noqa: E402
import sparql_server  # noqa: E402


def section(title: str) -> None:
    print("\n" + "=" * 74)
    print(title)
    print("=" * 74)


def extract_workbench_data(html_text: str) -> tuple[list[tuple[str, str]], dict[str, str]]:
    """Extrait les options <select> et le dictionnaire JSON presets du Workbench."""
    options = re.findall(r'<option value="([^"]+)">([^<]+)</option>', html_text)
    m = re.search(r"const presets = (\{.*?\});\s*function loadPreset", html_text, re.DOTALL)
    assert m is not None, "Bloc JavaScript 'const presets = ...' introuvable dans WORKBENCH_HTML"
    presets = json.loads(m.group(1))
    return options, presets


def _build_scenario_graph(
    owl_path: Path,
    match_cls_name: str,
    match_date: str,
    unavailabilities: list[dict],
) -> Graph:
    """Construit un graphe isolé basé sur le schéma réel + scénario temporel."""
    g = Graph()
    g.parse(str(owl_path), format="xml")

    m_uri = JSK.TestMatch_Scenario
    g.add((m_uri, RDF.type, OWL.NamedIndividual))
    g.add((m_uri, RDF.type, JSK[match_cls_name]))
    g.add((m_uri, JSK.saison, Literal("2025/2026", datatype=XSD.string)))
    g.add((m_uri, JSK.dateMatch, Literal(match_date, datatype=XSD.dateTime)))
    g.add((m_uri, JSK.equipeDomicile, JSK.EquipeSenior_JSK))
    g.add((m_uri, JSK.equipeExterieure, JSK.EquipeSenior_MCA))
    g.add((m_uri, JSK.seJoueDans, JSK.Stade_1))
    if match_cls_name in ("MatchChampionnat", "MatchCoupe"):
        g.add((m_uri, JSK.faitPartieDe, JSK.Competition_Championnat))

    for idx, spec in enumerate(unavailabilities, start=1):
        j_uri = JSK[f"TestJoueur_{idx}"]
        g.add((j_uri, RDF.type, OWL.NamedIndividual))
        g.add((j_uri, RDF.type, JSK.Joueur))
        g.add((j_uri, JSK.nom, Literal(spec["nom"], datatype=XSD.string)))
        g.add((j_uri, JSK.prenom, Literal(spec["prenom"], datatype=XSD.string)))
        g.add((j_uri, JSK.numeroMaillot, Literal(90 + idx, datatype=XSD.integer)))
        g.add((j_uri, JSK.appartientAEquipe, JSK.EquipeSenior_JSK))
        g.add((j_uri, JSK.joueAu, JSK.Poste_Attaquant))
        g.add((j_uri, JSK.estConvoquePour, m_uri))

        ind_uri = JSK[f"TestIndispo_{idx}"]
        g.add((ind_uri, RDF.type, OWL.NamedIndividual))
        g.add((ind_uri, RDF.type, JSK[spec["type_indispo"]]))
        g.add((ind_uri, JSK.dateDebutIndispo, Literal(spec["debut"], datatype=XSD.dateTime)))
        if spec.get("fin") is not None:
            g.add((ind_uri, JSK.dateFinIndispo, Literal(spec["fin"], datatype=XSD.dateTime)))
        g.add((ind_uri, JSK.statutDateFin, Literal(spec["statut_date_fin"], datatype=XSD.string)))
        g.add((ind_uri, JSK.statutSuivi, Literal(spec["statut_suivi"], datatype=XSD.string)))
        g.add((ind_uri, JSK.estActive, Literal(spec["est_active"], datatype=XSD.boolean)))
        # Déclaration via affecteJoueur uniquement : OWL-RL infère subitIndisponibilite
        g.add((ind_uri, JSK.affecteJoueur, j_uri))

    owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(g)
    return g


def run_cq5_on_scenario(
    owl_path: Path,
    match_cls_name: str,
    match_date: str,
    unavailabilities: list[dict],
) -> list[dict]:
    g = _build_scenario_graph(owl_path, match_cls_name, match_date, unavailabilities)
    m_uri = JSK.TestMatch_Scenario
    results = []
    for r in g.query(sparql_server.CQ5_TEMPORAL_CONFLICTS_QUERY):
        if str(r.match) == str(m_uri):
            results.append({
                "joueur": f"{r.prenom} {r.nom}",
                "match_uri": str(r.match),
                "date_match": str(r.dateMatch),
                "nature_conflit": str(r.typeIndispo).split("#")[-1],
                "date_debut": str(r.dateDebut),
                "date_fin": str(r.dateFin) if r.dateFin is not None else None,
                "statut_date_fin": str(r.statutDateFin) if r.statutDateFin is not None else None,
                "statut_suivi": str(r.statutSuivi),
                "statut_conflit": str(r.statutConflit),
            })
    return results


def test_temporal_limits_and_distinction(owl_path: Path, client: TestClient) -> None:
    """Teste les 7 limites temporelles distinctes + 4 contrôles complémentaires + CQ6."""
    section("6. TESTS DES 7 LIMITES TEMPORELLES + 4 CONTRÔLES + CQ6 (CONFIRMÉE/ESTIMÉE)")

    match_dt = "2026-03-14T20:00:00Z"

    # 1. Égalité exacte avec la date de début (dateMatch == dateDebutIndispo)
    r1 = run_cq5_on_scenario(owl_path, "MatchChampionnat", match_dt, [{
        "prenom": "Test", "nom": "EgalDebut", "type_indispo": "Suspension",
        "debut": match_dt, "fin": "2026-03-20T23:59:59Z",
        "statut_date_fin": "Confirmee", "statut_suivi": "En cours", "est_active": True,
    }])
    assert len(r1) == 1 and r1[0]["statut_conflit"] == "CONFLIT_CONFIRME", f"Lim 1 échouée: {r1}"
    print("[OK] Limite 1 (dateMatch == dateDebutIndispo exact) : 1 -> CONFLIT_CONFIRME")

    # 2. Match strictement après début et avant fin (dateDebut < dateMatch < dateFin)
    r2 = run_cq5_on_scenario(owl_path, "MatchChampionnat", match_dt, [{
        "prenom": "Test", "nom": "Interieur", "type_indispo": "Suspension",
        "debut": "2026-03-08T00:00:00Z", "fin": "2026-03-20T23:59:59Z",
        "statut_date_fin": "Confirmee", "statut_suivi": "En cours", "est_active": True,
    }])
    assert len(r2) == 1 and r2[0]["statut_conflit"] == "CONFLIT_CONFIRME", f"Lim 2 échouée: {r2}"
    print("[OK] Limite 2 (dateDebut < dateMatch < dateFin)      : 1 -> CONFLIT_CONFIRME")

    # 3. Égalité exacte avec la date de fin (dateMatch == dateFinIndispo)
    r3 = run_cq5_on_scenario(owl_path, "MatchChampionnat", match_dt, [{
        "prenom": "Test", "nom": "EgalFin", "type_indispo": "Suspension",
        "debut": "2026-03-08T00:00:00Z", "fin": match_dt,
        "statut_date_fin": "Confirmee", "statut_suivi": "En cours", "est_active": True,
    }])
    assert len(r3) == 1 and r3[0]["statut_conflit"] == "CONFLIT_CONFIRME", f"Lim 3 échouée: {r3}"
    print("[OK] Limite 3 (dateMatch == dateFinIndispo exact)   : 1 -> CONFLIT_CONFIRME")

    # 4. Match antérieur au début (dateMatch < dateDebutIndispo), même si estActive=true
    r4 = run_cq5_on_scenario(owl_path, "MatchChampionnat", match_dt, [{
        "prenom": "Test", "nom": "AvantDebut", "type_indispo": "Suspension",
        "debut": "2026-03-20T00:00:00Z", "fin": "2026-03-30T23:59:59Z",
        "statut_date_fin": "Confirmee", "statut_suivi": "En cours", "est_active": True,
    }])
    assert len(r4) == 0, f"Lim 4 échouée (faux positif futur): {r4}"
    print("[OK] Limite 4 (dateMatch < dateDebutIndispo)        : 0 ligne (aucun conflit)")

    # 5. Match postérieur à la fin (dateMatch > dateFinIndispo), même si estActive=true
    r5 = run_cq5_on_scenario(owl_path, "MatchChampionnat", match_dt, [{
        "prenom": "Test", "nom": "ApresFin", "type_indispo": "Suspension",
        "debut": "2026-03-01T00:00:00Z", "fin": "2026-03-10T23:59:59Z",
        "statut_date_fin": "Confirmee", "statut_suivi": "En cours", "est_active": True,
    }])
    assert len(r5) == 0, f"Lim 5 échouée (faux positif expiré): {r5}"
    print("[OK] Limite 5 (dateMatch > dateFinIndispo)          : 0 ligne (aucun conflit)")

    # 6. Date de fin inconnue
    r6 = run_cq5_on_scenario(owl_path, "MatchChampionnat", match_dt, [{
        "prenom": "Test", "nom": "FinInconnue", "type_indispo": "Suspension",
        "debut": "2026-03-08T00:00:00Z", "fin": None,
        "statut_date_fin": "Inconnue", "statut_suivi": "En cours", "est_active": True,
    }])
    assert len(r6) == 1 and r6[0]["statut_conflit"] == "DONNEE_INCOMPLETE", f"Lim 6 échouée: {r6}"
    print("[OK] Limite 6 (dateFinIndispo inconnue)             : 1 -> DONNEE_INCOMPLETE (0 confirmé)")

    # 7. Date de fin estimée (prévision médicale indicative) : CQ5 + CQ6
    r7 = run_cq5_on_scenario(owl_path, "MatchChampionnat", match_dt, [{
        "prenom": "Test", "nom": "FinEstimee", "type_indispo": "Blessure",
        "debut": "2026-03-02T00:00:00Z", "fin": "2026-03-23T23:59:59Z",
        "statut_date_fin": "Estimee", "statut_suivi": "En soins", "est_active": True,
    }])
    assert len(r7) == 1 and r7[0]["statut_conflit"] == "CONFLIT_ESTIME", f"Lim 7 CQ5 échouée: {r7}"

    # Vérifier dans CQ6 qu'un joueur avec fin Confirmee est exclu tandis que fin Estimee passe en A_CONFIRMER_DATE_ESTIMEE
    g_cq6 = _build_scenario_graph(owl_path, "MatchChampionnat", match_dt, [
        {
            "prenom": "Test", "nom": "ExcluConfirme", "type_indispo": "Suspension",
            "debut": "2026-03-02T00:00:00Z", "fin": "2026-03-23T23:59:59Z",
            "statut_date_fin": "Confirmee", "statut_suivi": "En cours", "est_active": True,
        },
        {
            "prenom": "Test", "nom": "GarderEstimee", "type_indispo": "Blessure",
            "debut": "2026-03-02T00:00:00Z", "fin": "2026-03-23T23:59:59Z",
            "statut_date_fin": "Estimee", "statut_suivi": "En soins", "est_active": True,
        },
    ])
    cq6_rows = {f"{r.prenom} {r.nom}": str(r.statutEligibilite) for r in g_cq6.query(sparql_server.CQ6_LINEUP_ELIGIBILITY_QUERY)}
    assert "Test ExcluConfirme" not in cq6_rows, f"Un joueur à fin Confirmee devait être exclu: {cq6_rows}"
    assert cq6_rows.get("Test GarderEstimee") == "A_CONFIRMER_DATE_ESTIMEE", f"Un joueur à fin Estimee ne devait pas être exclu: {cq6_rows}"
    print("[OK] Limite 7 (dateFinIndispo estimée, CQ5 + CQ6)   : CONFLIT_ESTIME / A_CONFIRMER_DATE_ESTIMEE")

    # 8. Anciennes indisponibilités clôturées sans faux conflit (base réelle + test estActive=false sans fin)
    base_conflicts = client.get("/conflicts").json()
    all_uris = [c["joueur_uri"] for c in base_conflicts["conflicts"] + base_conflicts["estimated_conflicts"] + base_conflicts["incomplete_data"]]
    assert not any(u.endswith("#Joueur_3") for u in all_uris), f"Faux positif Joueur_3: {all_uris}"
    r8 = run_cq5_on_scenario(owl_path, "MatchChampionnat", match_dt, [{
        "prenom": "Test", "nom": "Cloturee", "type_indispo": "Blessure",
        "debut": "2026-01-05T00:00:00Z", "fin": None,
        "statut_date_fin": "Inconnue", "statut_suivi": "Clôturée", "est_active": False,
    }])
    assert len(r8) == 0, f"Contrôle 8 échoué: {r8}"
    print("[OK] Contrôle 8 (Indisponibilités clôturées)       : 0 faux conflit")

    # 9. Joueur sain convoqué (Joueur_4)
    assert not any(u.endswith("#Joueur_4") for u in all_uris), f"Faux positif Joueur_4: {all_uris}"
    print("[OK] Contrôle 9 (Joueur convoqué sain Joueur_4)    : non sélectionné (0 conflit)")

    # 10. Joueur indisponible non convoqué (Joueur_2)
    assert not any(u.endswith("#Joueur_2") for u in all_uris), f"Faux positif Joueur_2: {all_uris}"
    print("[OK] Contrôle 10 (Joueur non convoqué Joueur_2)     : non sélectionné (0 conflit)")

    # 11. Symétrie Blessure/Suspension confirmées sur MatchChampionnat vs exclusion MatchAmical
    r11_off = run_cq5_on_scenario(owl_path, "MatchChampionnat", match_dt, [
        {
            "prenom": "Test", "nom": "BlesseOff", "type_indispo": "Blessure",
            "debut": "2026-03-08T00:00:00Z", "fin": "2026-03-20T23:59:59Z",
            "statut_date_fin": "Confirmee", "statut_suivi": "En soins", "est_active": True,
        },
        {
            "prenom": "Test", "nom": "SuspOff", "type_indispo": "Suspension",
            "debut": "2026-03-08T00:00:00Z", "fin": "2026-03-20T23:59:59Z",
            "statut_date_fin": "Confirmee", "statut_suivi": "En cours", "est_active": True,
        },
    ])
    assert sorted(x["nature_conflit"] for x in r11_off if x["statut_conflit"] == "CONFLIT_CONFIRME") == ["Blessure", "Suspension"]

    r11_ami = run_cq5_on_scenario(owl_path, "MatchAmical", match_dt, [
        {
            "prenom": "Test", "nom": "BlesseAmi", "type_indispo": "Blessure",
            "debut": "2026-03-08T00:00:00Z", "fin": "2026-03-20T23:59:59Z",
            "statut_date_fin": "Confirmee", "statut_suivi": "En soins", "est_active": True,
        },
        {
            "prenom": "Test", "nom": "SuspAmi", "type_indispo": "Suspension",
            "debut": "2026-03-08T00:00:00Z", "fin": "2026-03-20T23:59:59Z",
            "statut_date_fin": "Confirmee", "statut_suivi": "En cours", "est_active": True,
        },
    ])
    assert len(r11_ami) == 0, f"Un MatchAmical ne doit pas déclencher CQ5: {r11_ami}"
    print("[OK] Contrôle 11 (Symétrie Blessure+Suspension/Ami) : 2 CONFLIT_CONFIRME en officiel, 0 en amical")


def main() -> None:
    parser = argparse.ArgumentParser(description="Suite de validation complète de l'ontologie JSK.")
    parser.add_argument("--rebuild", action="store_true", help="Régénère .owl et .ttl depuis build_ontology.py avant validation.")
    parser.add_argument("--skip-source-check", action="store_true", help="Ne compare pas .owl avec build_ontology.py (utile après édition Protégé).")
    parser.add_argument("--offline", action="store_true", help="Ignore le test réseau fédéré Wikidata SERVICE.")
    args = parser.parse_args()

    section("1. VÉRIFICATION STRUCTURELLE SANS ÉCRASEMENT SILENCIEUX (25 CLASSES)")
    owl_path = ONTOLOGY_DIR / "jsk_ontology.owl"
    ttl_path = ONTOLOGY_DIR / "jsk_ontology.ttl"

    if args.rebuild:
        build_ontology.main()
        sparql_server.init_knowledge_base()
    else:
        assert owl_path.exists() and ttl_path.exists(), (
            "Fichiers .owl/.ttl introuvables : exécutez build_ontology.py ou verify_and_query.py --rebuild."
        )

    g_owl = Graph().parse(str(owl_path), format="xml")
    g_ttl = Graph().parse(str(ttl_path), format="turtle")
    assert len(g_owl) == len(g_ttl), f"Désynchronisation OWL ({len(g_owl)}) != TTL ({len(g_ttl)})"
    assert g_owl.isomorphic(g_ttl), "Les graphes jsk_ontology.owl et jsk_ontology.ttl ne sont pas isomorphes !"

    if not args.skip_source_check and not args.rebuild:
        g_src = build_ontology.build_jsk_graph()
        assert g_owl.isomorphic(g_src), (
            "jsk_ontology.owl diverge de build_ontology.py ! Relancez avec --rebuild "
            "pour régénérer ou --skip-source-check si l'ontologie a été modifiée dans Protégé."
        )
        print("[OK] Protection anti-écrasement : .owl/.ttl synchronisés avec build_ontology.py sans réécriture.")

    # Vérification absence de règle SWRL à built-ins incompatibles avec HermiT
    swrl_rules = list(g_owl.subjects(RDF.type, SWRL_IMP))
    assert len(swrl_rules) == 0, f"Règles SWRL inattendues dans .owl : {swrl_rules}"

    # Vérification des propriétés temporelles dateDebutIndispo / dateFinIndispo / statutDateFin
    for fmt_name, g_cur in (("OWL", g_owl), ("TTL", g_ttl)):
        for prop_uri, expected_rng in ((JSK.dateFinIndispo, XSD.dateTime), (JSK.statutDateFin, XSD.string)):
            assert (prop_uri, RDF.type, OWL.DatatypeProperty) in g_cur, f"{fmt_name}: {prop_uri} absent"
            assert (prop_uri, RDF.type, OWL.FunctionalProperty) in g_cur, f"{fmt_name}: {prop_uri} non fonctionnelle"
            assert (prop_uri, RDFS.domain, JSK.Indisponibilite) in g_cur, f"{fmt_name}: domaine {prop_uri} incorrect"
            assert (prop_uri, RDFS.range, expected_rng) in g_cur, f"{fmt_name}: range {prop_uri} incorrect"
        fin_bl1 = list(g_cur.objects(JSK.Blessure_1, JSK.dateFinIndispo))
        st_bl1 = list(g_cur.objects(JSK.Blessure_1, JSK.statutDateFin))
        fin_hist = list(g_cur.objects(JSK.Blessure_Historique_1, JSK.dateFinIndispo))
        st_hist = list(g_cur.objects(JSK.Blessure_Historique_1, JSK.statutDateFin))
        fin_sp1 = list(g_cur.objects(JSK.Suspension_1, JSK.dateFinIndispo))
        st_sp1 = list(g_cur.objects(JSK.Suspension_1, JSK.statutDateFin))
        assert len(fin_bl1) == 1 and str(fin_bl1[0]).startswith("2026-03-23") and [str(x) for x in st_bl1] == ["Estimee"]
        assert len(fin_hist) == 1 and str(fin_hist[0]).startswith("2026-01-15") and [str(x) for x in st_hist] == ["Confirmee"]
        assert fin_sp1 == [] and [str(x) for x in st_sp1] == ["Inconnue"]

    local_classes = [c for c in g_owl.subjects(RDF.type, OWL.Class) if str(c).startswith(BASE_URI)]
    local_ops = [p for p in g_owl.subjects(RDF.type, OWL.ObjectProperty) if str(p).startswith(BASE_URI)]
    local_dps = [p for p in g_owl.subjects(RDF.type, OWL.DatatypeProperty) if str(p).startswith(BASE_URI)]
    local_inds = [i for i in g_owl.subjects(RDF.type, OWL.NamedIndividual) if str(i).startswith(BASE_URI)]
    sameas_links = list(g_owl.triples((None, OWL.sameAs, None)))
    close_links = list(g_owl.triples((None, SKOS.closeMatch, None)))

    assert len(local_classes) == 25, f"Attendu 25 classes JSK, trouvé {len(local_classes)}"
    assert len(local_ops) == 30, f"Attendu 30 ObjectProperty JSK, trouvé {len(local_ops)}"
    assert len(local_dps) == 37, f"Attendu 37 DatatypeProperty JSK, trouvé {len(local_dps)}"
    assert len(local_inds) == 28, f"Attendu 28 individus JSK, trouvé {len(local_inds)}"
    assert len(sameas_links) == 15, f"Attendu 15 owl:sameAs, trouvé {len(sameas_links)}"
    assert len(close_links) == 1, f"Attendu 1 skos:closeMatch, trouvé {len(close_links)}"
    print(
        f"[OK] Structure & isomorphisme OWL/TTL : {len(g_owl)} triplets | 25 classes | "
        f"30 OP | 37 DP | 28 individus | 15 owl:sameAs + 1 skos:closeMatch"
    )

    section("2. VALIDATION OWL 2 DL SOUS HERMIT (OWLREADY2)")
    world = owlready2.World()
    onto = world.get_ontology(str(owl_path)).load()
    with onto:
        owlready2.sync_reasoner_hermit(world, infer_property_values=True)

    unsat = list(world.inconsistent_classes())
    assert len(unsat) == 0, f"Classes inconsistantes détectées : {unsat}"
    print("[OK] HermiT : ontologie 100 % consistante (0 classe inconsistante)")

    expected_dl = {
        "IndisponibiliteActive": ["Blessure_1", "Suspension_1"],
        "MatchOfficiel": ["Match_1", "Match_2", "Match_4"],
        "Buteur": ["Joueur_3"],
        "JoueurIndisponible": ["Joueur_1", "Joueur_2"],
        "JoueurEnConflitSelection": ["Joueur_1"],
    }
    for cls_name, exp_inds in expected_dl.items():
        got = sorted(i.name for i in onto[cls_name].instances() if str(i.iri).startswith(BASE_URI))
        assert got == sorted(exp_inds), f"{cls_name}: attendu {exp_inds}, obtenu {got}"
        print(f"  - {cls_name:28s} -> {got}")

    # Contre-test d'inconsistance sur Match_1 (MatchChampionnat ⊓ MatchAmical = ⊥)
    w_bad = owlready2.World()
    onto_bad = w_bad.get_ontology(str(owl_path)).load()
    with tempfile.NamedTemporaryFile(suffix=".owl", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        onto_bad["Match_1"].is_a.append(onto_bad["MatchAmical"])
        onto_bad.save(file=str(tmp_path), format="rdfxml")
        w_check = owlready2.World()
        onto_check = w_check.get_ontology(str(tmp_path)).load()
        caught_inconsistent = False
        try:
            with onto_check:
                owlready2.sync_reasoner_hermit(w_check)
        except owlready2.OwlReadyInconsistentOntologyError:
            caught_inconsistent = True
        assert caught_inconsistent, "Le contre-test d'inconsistance sur Match_1 n'a pas levé d'erreur !"
        print("[OK] Contre-test HermiT : Match_1 typé simultanément Championnat+Amical -> Inconsistance détectée")
    finally:
        tmp_path.unlink(missing_ok=True)

    section("3. ENDPOINT SPARQL 1.1 & STATISTIQUES DYNAMIQUES OWL-RL (/stats)")
    client = TestClient(sparql_server.app)
    stats = client.get("/stats").json()
    print("[INFO] /stats =", json.dumps(stats, ensure_ascii=False, indent=2))

    assert stats["named_classes"] == 25
    assert stats["object_properties"] == 30
    assert stats["datatype_properties"] == 37
    assert stats["named_individuals"] == 28
    assert stats["external_linked_data_sameAs"] == 15
    assert stats["external_linked_data_closeMatch"] == 1
    assert stats["external_linked_data_total"] == 16
    assert stats["asserted_triples"] == len(g_owl) > 0
    assert stats["reasoned_triples_owlrl"] > stats["asserted_triples"]
    assert stats["inferred_new_triples"] == stats["reasoned_triples_owlrl"] - stats["asserted_triples"]
    bd = stats["inferred_breakdown"]
    assert sum(bd.values()) == stats["inferred_new_triples"], f"Somme breakdown != total inféré: {bd}"
    assert bd["domain_rdf_type_inferences"] > 0
    assert bd["domain_object_role_inferences"] > 0
    assert bd["sameAs_equality_expansion"] > 0
    assert stats["consistent"] is True and stats["owl_nothing_instances"] == []

    section("4. SYNCHRONISATION statutDisponibilite <-> IndisponibiliteActive")
    sync_q = """
    PREFIX jsk: <http://www.ummto.dz/ontologies/2026/jsk-football#>
    SELECT ?j ?statut ?ind ?typeIndispo
    WHERE {
      ?j a jsk:Joueur ; jsk:statutDisponibilite ?statut .
      FILTER(STRSTARTS(STR(?j), "http://www.ummto.dz/ontologies/2026/jsk-football#"))
      OPTIONAL {
        ?j jsk:subitIndisponibilite ?ind .
        ?ind a jsk:IndisponibiliteActive ; a ?typeIndispo .
        FILTER(?typeIndispo IN (jsk:Blessure, jsk:Suspension))
      }
    }
    ORDER BY ?j
    """
    sync_res = client.get("/sparql", params={"query": sync_q}, headers={"Accept": "application/sparql-results+json"}).json()
    player_state: dict[str, dict] = defaultdict(lambda: {"statut": None, "types": set()})
    for b in sync_res["results"]["bindings"]:
        jid = b["j"]["value"].split("#")[-1]
        player_state[jid]["statut"] = b["statut"]["value"]
        if "typeIndispo" in b:
            player_state[jid]["types"].add(b["typeIndispo"]["value"].split("#")[-1])

    assert len(player_state) == 4
    for jid, info in sorted(player_state.items()):
        statut, act = info["statut"], info["types"]
        if "Suspension" in act:
            assert statut == "Suspendu"
        elif "Blessure" in act:
            assert statut == "Blessé"
        else:
            assert statut == "Disponible"
        print(f"  - {jid}: statutDisponibilite='{statut}' | IndisponibiliteActive={sorted(act)}")
    print("[OK] Synchronisation 4/4 vérifiée.")

    section("5. VALIDATION WORKBENCH (CQ1..CQ12 HARMONISÉES) & API REST")
    options, presets = extract_workbench_data(client.get("/").text)
    expected_keys = [f"cq{i}" for i in range(1, 13)]
    assert [opt[0] for opt in options] == expected_keys, f"Menu Workbench incomplet: {options}"
    assert list(presets.keys()) == expected_keys, f"Presets JS incomplets: {list(presets.keys())}"
    for k in expected_keys:
        assert presets[k] == sparql_server.COMPETENCY_QUERIES[k]["sparql"]

    def run_cq(key: str) -> list[dict]:
        resp = client.get(
            "/sparql",
            params={"query": presets[key]},
            headers={"Accept": "application/sparql-results+json"},
        )
        assert resp.status_code == 200, f"{key} HTTP {resp.status_code}: {resp.text}"
        return resp.json()["results"]["bindings"]

    # CQ1
    r1 = run_cq("cq1")
    cq1_rows = [(b["nomEquipe"]["value"], b["division"]["value"], b["nomEntraineur"]["value"]) for b in r1]
    assert cq1_rows == [
        ("JS Kabylie Senior", "Ligue 1 Mobilis", "Karim Belhocine"),
        ("JS Kabylie U21", "Ligue 1 Mobilis U21", "Non renseigné"),
    ], f"CQ1 inattendu: {cq1_rows}"
    print(f"[OK] CQ1  : {len(r1)} lignes {cq1_rows}")

    # CQ2
    r2 = run_cq("cq2")
    assert len(r2) == 5, f"CQ2 attendu 5 lignes, obtenu {len(r2)}"
    print(f"[OK] CQ2  : {len(r2)} lignes effectif-poste (4 joueurs)")

    # CQ3
    r3 = run_cq("cq3")
    assert len(r3) == 1 and r3[0]["nom"]["value"] == "Berkane" and int(r3[0]["minute"]["value"]) == 34
    print(f"[OK] CQ3  : {r3[0]['prenom']['value']} {r3[0]['nom']['value']} (34e min)")

    # CQ4 (POST /sparql CSV)
    csv_resp = client.post(
        "/sparql",
        content=presets["cq4"].encode("utf-8"),
        headers={"Content-Type": "application/sparql-query", "Accept": "text/csv"},
    )
    assert csv_resp.status_code == 200
    rows_cq4 = list(csv.DictReader(io.StringIO(csv_resp.text)))
    assert [(r["nom"], r["statutDateFin"]) for r in rows_cq4] == [("Bada", "Inconnue"), ("Guendouz", "Estimee")]
    assert rows_cq4[0]["dateFin"] == "" and rows_cq4[1]["dateFin"].startswith("2026-03-23")
    print(f"[OK] CQ4  : {[(r['nom'], r['statutDateFin']) for r in rows_cq4]}")

    # CQ5 + /conflicts
    r5 = run_cq("cq5")
    assert len(r5) == 1 and r5[0]["statutConflit"]["value"] == "DONNEE_INCOMPLETE"
    conflicts = client.get("/conflicts").json()
    assert conflicts["conflict_count"] == 0 and conflicts["estimated_count"] == 0 and conflicts["incomplete_count"] == 1
    assert conflicts["incomplete_data"][0]["joueur"] == "Arthur Bada"
    print("[OK] CQ5  : 0 confirmé, 0 estimé, 1 donnée incomplète (Arthur Bada sur Match_4)")

    # CQ6 + /recommend-lineup (distinction ELIGIBLE / A_CONFIRMER_DATE_ESTIMEE / A_VERIFIER_FIN_INCONNUE)
    r6 = run_cq("cq6")
    assert len(r6) == 5
    cq6_states = {(b["nom"]["value"], b["codePoste"]["value"]): b["statutEligibilite"]["value"] for b in r6}
    assert cq6_states == {
        ("Berkane", "ATT"): "ELIGIBLE",
        ("Madani", "DEF"): "ELIGIBLE",
        ("Guendouz", "GB"): "A_CONFIRMER_DATE_ESTIMEE",
        ("Bada", "DEF"): "A_VERIFIER_FIN_INCONNUE",
        ("Bada", "MIL"): "A_VERIFIER_FIN_INCONNUE",
    }, f"CQ6 inattendu: {cq6_states}"
    rec_all = client.get("/recommend-lineup", params={"match_id": "Match_4"}).json()
    rec_att = client.get("/recommend-lineup", params={"match_id": "Match_4", "poste": "ATT"}).json()
    rec_m1 = client.get("/recommend-lineup", params={"match_id": "Match_1"}).json()
    assert rec_all["eligible_count"] == 2 and rec_all["estimated_confirmation_count"] == 1 and rec_all["pending_verification_count"] == 1
    assert rec_att["eligible_count"] == 1 and rec_att["recommendations"][0]["nom_complet"] == "Redouane Berkane"
    assert rec_m1["eligible_count"] == 4 and rec_m1["estimated_confirmation_count"] == 0 and rec_m1["pending_verification_count"] == 0
    print(f"[OK] CQ6  : Match_4 -> 2 éligibles, 1 estimé à confirmer (Guendouz), 1 vérif. fin inconnue (Bada) ; Match_1 -> 4 éligibles")

    # CQ7
    r7 = run_cq("cq7")
    assert len(r7) == 4
    minutes = [int(b["minute"]["value"]) for b in r7 if "minute" in b]
    matches = sorted({b["m"]["value"].split("#")[-1] for b in r7})
    assert matches == ["Match_1", "Match_2", "Match_4"] and minutes == [34, 52, 92]
    print(f"[OK] CQ7  : 3 matchs officiels {matches}, événements {minutes}")

    # CQ8
    r8 = run_cq("cq8")
    assert len(r8) == 16
    sameas_r8 = [b for b in r8 if b["typeLien"]["value"] == str(OWL.sameAs)]
    close_r8 = [b for b in r8 if b["typeLien"]["value"] == str(SKOS.closeMatch)]
    assert len(sameas_r8) == 15 and len(close_r8) == 1
    assert close_r8[0]["entiteLocale"]["value"].endswith("#Stade_1")
    print("[OK] CQ8  : 16 liens vérifiés (15 owl:sameAs + 1 skos:closeMatch)")

    # CQ9
    r9 = run_cq("cq9")
    assert len(r9) == 1 and r9[0]["indispo"]["value"].endswith("#Suspension_1") and r9[0]["statutDateFin"]["value"] == "Inconnue"
    print("[OK] CQ9  : 1 indisponibilité sans dateFinIndispo (Suspension_1, statutDateFin=Inconnue)")

    # CQ10
    r10 = run_cq("cq10")
    assert len(r10) == 2
    assert {b["couleur"]["value"]: int(b["totalCartons"]["value"]) for b in r10} == {"Jaune": 1, "Rouge": 1}
    print("[OK] CQ10 : Bilan disciplinaire Arthur Bada (Jaune=1, Rouge=1)")

    # CQ11
    r11 = run_cq("cq11")
    m_ids = [b["m"]["value"].split("#")[-1] for b in r11]
    assert m_ids == ["Match_3", "Match_1", "Match_2", "Match_4"]
    print(f"[OK] CQ11 : Calendrier 2025/2026 ordonné {m_ids}")

    # CQ12
    r12 = run_cq("cq12")
    assert len(r12) == 1 and r12[0]["nom"]["value"] == "Bada" and int(r12[0]["nbPostes"]["value"]) == 2 and int(r12[0]["nbMatchsOfficiels"]["value"]) == 2
    print("[OK] CQ12 : Arthur Bada (2 postes, 2 matchs officiels)")

    test_temporal_limits_and_distinction(owl_path, client)

    section("7. TEST RÉEL DE LA REQUÊTE FÉDÉRÉE WIKIDATA (SERVICE)")
    if args.offline:
        print("[SKIP] Mode --offline activé : requête fédérée SERVICE non exécutée.")
    else:
        fed_resp = client.get(
            "/sparql",
            params={"query": sparql_server.FEDERATED_WIKIDATA_STADE_QUERY},
            headers={"Accept": "application/sparql-results+json"},
        )
        if fed_resp.status_code == 200:
            rows_fed = fed_resp.json()["results"]["bindings"]
            assert len(rows_fed) == 1, f"Attendu 1 ligne Wikidata, obtenu {rows_fed}"
            rf = rows_fed[0]
            assert rf["nomLocal"]["value"] == "Stade Hocine Aït Ahmed"
            assert int(rf["capaciteLocale"]["value"]) == 50766
            assert rf["entiteWikidata"]["value"] == "http://www.wikidata.org/entity/Q3495484"
            assert "coordonneesGPS" in rf and "imageWikimedia" in rf
            print(
                f"[OK] SERVICE Wikidata en direct : {rf['entiteWikidata']['value']} | "
                f"GPS={rf['coordonneesGPS']['value']}"
            )
        elif fed_resp.status_code in (502, 504):
            print(f"[WARN] Requête fédérée non exécutable ({fed_resp.status_code}) : {fed_resp.json().get('detail')}")
        else:
            raise AssertionError(f"Erreur inattendue sur SERVICE Wikidata ({fed_resp.status_code}): {fed_resp.text}")

    section("SUCCÈS : TOUTES LES VALIDATIONS ONT RÉUSSI")


if __name__ == "__main__":
    main()
