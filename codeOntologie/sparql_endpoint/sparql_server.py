r"""
SPARQL 1.1 Endpoint & Semantic Web Services for the JS Kabylie (JSK) Ontology
=============================================================================
Implements:
  - W3C SPARQL 1.1 Protocol (GET /sparql & POST /sparql) with Content Negotiation
    (application/sparql-results+json, application/sparql-results+xml, text/csv, text/turtle)
    and explicit timeout / network error handling for federated SERVICE queries
  - Automatic OWL 2 RL Deductive Reasoning (materializing inverse roles, class hierarchies,
    defined concepts: Buteur, IndisponibiliteActive, JoueurIndisponible,
    MatchOfficiel, JoueurEnConflitSelection)
  - Full 12 Competency Questions (CQ1..CQ12) aligned across Workbench UI & verification suite
  - REST Semantic Services (/stats, /conflicts, /recommend-lineup)

Launch:
  ..\.venv\Scripts\python.exe -m uvicorn sparql_server:app --reload --port 8000

Authors: Belhadj Amar & Tareb Djillali (M2 SII - UMMTO, Mme AIT YAKOUB)
"""

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
import csv
import html
import io
import json
from pathlib import Path
import re
from typing import Optional
import urllib.error

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from rdflib import Graph, Namespace
from rdflib.namespace import OWL, RDF, SKOS
import owlrl

BASE_IRI = "http://www.ummto.dz/ontologies/2026/jsk-football#"
JSK = Namespace(BASE_IRI)
ONTOLOGY_PATH = Path(__file__).resolve().parent.parent / "ontology" / "jsk_ontology.owl"
FEDERATED_TIMEOUT_SECONDS = 20.0

app = FastAPI(
    title="JSK Football Club — OWL & SPARQL 1.1 Endpoint",
    description=(
        "Endpoint SPARQL 1.1 et services sémantiques basés sur l'ontologie OWL 2 DL "
        "de la Jeunesse Sportive de Kabylie (M2 SII — UMMTO)."
    ),
    version="2.1.0",
)

RAW_GRAPH = Graph()
REASONED_GRAPH = Graph()


def init_knowledge_base() -> None:
    """Charge l'ontologie OWL/XML et calcule sa clôture déductive OWL 2 RL."""
    global RAW_GRAPH, REASONED_GRAPH
    if not ONTOLOGY_PATH.exists():
        raise FileNotFoundError(f"Ontology file not found at {ONTOLOGY_PATH}")
    RAW_GRAPH = Graph()
    RAW_GRAPH.parse(str(ONTOLOGY_PATH), format="xml")

    REASONED_GRAPH = Graph()
    for prefix, ns in RAW_GRAPH.namespaces():
        REASONED_GRAPH.bind(prefix, ns)
    for triple in RAW_GRAPH:
        REASONED_GRAPH.add(triple)

    owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(REASONED_GRAPH)


init_knowledge_base()


# ---------------------------------------------------------------------------
# Catalogue harmonisé des 12 Questions de Compétence (CQ1 .. CQ12)
# ---------------------------------------------------------------------------
COMPETENCY_QUERIES: dict[str, dict[str, str]] = {
    "cq1": {
        "code": "CQ1",
        "title": "CQ1 — Équipes de la JSK, divisions et entraîneur",
        "sparql": """PREFIX jsk: <http://www.ummto.dz/ontologies/2026/jsk-football#>
SELECT DISTINCT ?nomEquipe ?division (COALESCE(?nomComplet, "Non renseigné") AS ?nomEntraineur)
WHERE {
  jsk:JSK jsk:possedeEquipe ?eq .
  ?eq jsk:nomEquipe ?nomEquipe ;
      jsk:division ?division .
  OPTIONAL {
    ?entraineur jsk:entraine ?eq ;
                jsk:prenom ?prenom ;
                jsk:nom ?nom .
    FILTER(STRSTARTS(STR(?entraineur), "http://www.ummto.dz/ontologies/2026/jsk-football#"))
    BIND(CONCAT(?prenom, " ", ?nom) AS ?nomComplet)
  }
}
ORDER BY ?nomEquipe""",
    },
    "cq2": {
        "code": "CQ2",
        "title": "CQ2 — Effectif senior, maillots, postes et statut",
        "sparql": """PREFIX jsk: <http://www.ummto.dz/ontologies/2026/jsk-football#>
SELECT DISTINCT ?prenom ?nom ?maillot ?posteLibelle ?statut
WHERE {
  ?j a jsk:Joueur ;
     jsk:appartientAEquipe jsk:EquipeSenior_JSK ;
     jsk:prenom ?prenom ;
     jsk:nom ?nom ;
     jsk:numeroMaillot ?maillot ;
     jsk:joueAu ?p ;
     jsk:statutDisponibilite ?statut .
  ?p jsk:libellePoste ?posteLibelle .
}
ORDER BY ?maillot ?posteLibelle""",
    },
    "cq3": {
        "code": "CQ3",
        "title": "CQ3 — Buteurs inférés (jsk:Buteur), minute et type de but",
        "sparql": """PREFIX jsk: <http://www.ummto.dz/ontologies/2026/jsk-football#>
SELECT DISTINCT ?buteur ?prenom ?nom ?but ?minute ?typeBut ?matchDate
WHERE {
  ?buteur a jsk:Buteur ;
          jsk:prenom ?prenom ;
          jsk:nom ?nom ;
          jsk:aMarque ?but .
  ?but jsk:minuteMatch ?minute ;
       jsk:typeBut ?typeBut ;
       jsk:seProduitDans ?m .
  ?m jsk:dateMatch ?matchDate .
}
ORDER BY ?matchDate ?minute""",
    },
    "cq4": {
        "code": "CQ4",
        "title": "CQ4 — Joueurs activement indisponibles, motif, période et statut de fin",
        "sparql": """PREFIX jsk: <http://www.ummto.dz/ontologies/2026/jsk-football#>
SELECT DISTINCT ?nom ?prenom ?typeIndispo ?dateDebut ?dateFin ?statutDateFin ?statutSuivi
WHERE {
  ?j a jsk:JoueurIndisponible ;
     jsk:nom ?nom ;
     jsk:prenom ?prenom ;
     jsk:subitIndisponibilite ?ind .
  ?ind a jsk:IndisponibiliteActive ;
       a ?typeIndispo ;
       jsk:dateDebutIndispo ?dateDebut ;
       jsk:statutSuivi ?statutSuivi .
  OPTIONAL { ?ind jsk:dateFinIndispo ?dateFin . }
  OPTIONAL { ?ind jsk:statutDateFin ?statutDateFin . }
  FILTER(?typeIndispo IN (jsk:Blessure, jsk:Suspension))
}
ORDER BY ?nom""",
    },
    "cq5": {
        "code": "CQ5",
        "title": "CQ5 — Détection temporelle des conflits (confirmé / estimé / incomplet)",
        "sparql": """PREFIX jsk: <http://www.ummto.dz/ontologies/2026/jsk-football#>
SELECT DISTINCT ?joueur ?prenom ?nom ?match ?dateMatch ?indispo ?typeIndispo
                ?dateDebut ?dateFin ?statutDateFin ?statutSuivi ?statutConflit
WHERE {
  ?joueur a jsk:Joueur ;
          jsk:prenom ?prenom ;
          jsk:nom ?nom ;
          jsk:estConvoquePour ?match ;
          jsk:subitIndisponibilite ?indispo .
  ?match a jsk:MatchOfficiel ;
         jsk:dateMatch ?dateMatch .
  ?indispo a ?typeIndispo ;
           jsk:dateDebutIndispo ?dateDebut ;
           jsk:statutSuivi ?statutSuivi .
  OPTIONAL { ?indispo jsk:dateFinIndispo ?dateFin . }
  OPTIONAL { ?indispo jsk:statutDateFin ?statutDateFin . }
  OPTIONAL { ?indispo jsk:estActive ?estActive . }
  FILTER(?typeIndispo IN (jsk:Blessure, jsk:Suspension))
  FILTER(STRSTARTS(STR(?joueur), "http://www.ummto.dz/ontologies/2026/jsk-football#"))
  FILTER(?dateMatch >= ?dateDebut)
  FILTER(
    (BOUND(?dateFin) && ?dateMatch <= ?dateFin) ||
    (!BOUND(?dateFin) && (!BOUND(?estActive) || ?estActive = true))
  )
  BIND(
    IF(BOUND(?dateFin) && BOUND(?statutDateFin) && ?statutDateFin = "Confirmee",
       "CONFLIT_CONFIRME",
       IF(BOUND(?dateFin), "CONFLIT_ESTIME", "DONNEE_INCOMPLETE")
    ) AS ?statutConflit
  )
}
ORDER BY ?statutConflit ?nom ?dateMatch""",
    },
    "cq6": {
        "code": "CQ6",
        "title": "CQ6 — Recommandation d'effectif pour Match_4 (confirmée vs estimée vs inconnue)",
        "sparql": """PREFIX jsk: <http://www.ummto.dz/ontologies/2026/jsk-football#>
SELECT DISTINCT ?prenom ?nom ?maillot ?codePoste ?libellePoste ?dateMatch ?statutEligibilite
WHERE {
  BIND(jsk:Match_4 AS ?match)
  ?match a jsk:MatchOfficiel ;
         jsk:dateMatch ?dateMatch ;
         jsk:opposeEquipe jsk:EquipeSenior_JSK .
  ?j a jsk:Joueur ;
     jsk:appartientAEquipe jsk:EquipeSenior_JSK ;
     jsk:prenom ?prenom ;
     jsk:nom ?nom ;
     jsk:numeroMaillot ?maillot ;
     jsk:joueAu ?poste .
  ?poste jsk:codePoste ?codePoste ;
         jsk:libellePoste ?libellePoste .
  FILTER NOT EXISTS {
    ?j jsk:subitIndisponibilite ?indConf .
    ?indConf a ?tConf ;
             jsk:dateDebutIndispo ?dDebConf ;
             jsk:dateFinIndispo ?dFinConf ;
             jsk:statutDateFin ?stConf .
    FILTER(?tConf IN (jsk:Blessure, jsk:Suspension))
    FILTER(?stConf = "Confirmee")
    FILTER(?dateMatch >= ?dDebConf && ?dateMatch <= ?dFinConf)
  }
  BIND(
    IF(EXISTS {
         ?j jsk:subitIndisponibilite ?indEst .
         ?indEst a ?tEst ;
                 jsk:dateDebutIndispo ?dDebEst ;
                 jsk:dateFinIndispo ?dFinEst ;
                 jsk:statutDateFin ?stEst .
         FILTER(?tEst IN (jsk:Blessure, jsk:Suspension))
         FILTER(?stEst = "Estimee")
         FILTER(?dateMatch >= ?dDebEst && ?dateMatch <= ?dFinEst)
       },
       "A_CONFIRMER_DATE_ESTIMEE",
       IF(EXISTS {
            ?j jsk:subitIndisponibilite ?indInc .
            ?indInc a ?tInc ;
                    jsk:dateDebutIndispo ?dDebInc ;
                    jsk:estActive ?actInc .
            FILTER(?tInc IN (jsk:Blessure, jsk:Suspension))
            FILTER(?actInc = true)
            FILTER NOT EXISTS { ?indInc jsk:dateFinIndispo ?anyFin }
            FILTER(?dateMatch >= ?dDebInc)
          },
          "A_VERIFIER_FIN_INCONNUE",
          "ELIGIBLE"
       )
    ) AS ?statutEligibilite
  )
}
ORDER BY ?statutEligibilite ?codePoste ?maillot""",
    },
    "cq7": {
        "code": "CQ7",
        "title": "CQ7 — Matchs officiels, stades, compétitions et chronologie des événements",
        "sparql": """PREFIX jsk: <http://www.ummto.dz/ontologies/2026/jsk-football#>
SELECT DISTINCT ?m ?dateMatch ?stadeNom ?compNom ?ev ?minute
WHERE {
  ?m a jsk:MatchOfficiel ;
     jsk:dateMatch ?dateMatch ;
     jsk:seJoueDans ?s ;
     jsk:faitPartieDe ?c .
  ?s jsk:nomStade ?stadeNom .
  ?c jsk:nomCompetition ?compNom .
  OPTIONAL {
    ?ev a jsk:EvenementDeMatch ;
        jsk:seProduitDans ?m ;
        jsk:minuteMatch ?minute .
  }
}
ORDER BY ?dateMatch ?minute""",
    },
    "cq8": {
        "code": "CQ8",
        "title": "CQ8 — Alignements Linked Open Data DBpedia & Wikidata",
        "sparql": """PREFIX owl: <http://www.w3.org/2002/07/owl#>
PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT DISTINCT ?entiteLocale ?label ?typeLien ?uriExterne
WHERE {
  VALUES ?typeLien { owl:sameAs skos:closeMatch }
  ?entiteLocale ?typeLien ?uriExterne ;
                rdfs:label ?label .
  FILTER(LANG(?label) = "fr" && STRSTARTS(STR(?entiteLocale), "http://www.ummto.dz/ontologies/2026/jsk-football#"))
  FILTER(STRSTARTS(STR(?uriExterne), "http://dbpedia.org/") || STRSTARTS(STR(?uriExterne), "http://www.wikidata.org/"))
}
ORDER BY ?entiteLocale ?typeLien ?uriExterne""",
    },
    "cq9": {
        "code": "CQ9",
        "title": "CQ9 — Audit des indisponibilités sans date de fin connue",
        "sparql": """PREFIX jsk: <http://www.ummto.dz/ontologies/2026/jsk-football#>
SELECT DISTINCT ?indispo ?typeIndispo ?prenom ?nom ?dateDebut ?statutDateFin ?statutSuivi ?estActive ?nbMatchs
WHERE {
  ?indispo a ?typeIndispo ;
           jsk:affecteJoueur ?j ;
           jsk:dateDebutIndispo ?dateDebut ;
           jsk:statutDateFin ?statutDateFin ;
           jsk:statutSuivi ?statutSuivi ;
           jsk:estActive ?estActive .
  ?j jsk:prenom ?prenom ;
     jsk:nom ?nom .
  FILTER(?typeIndispo IN (jsk:Blessure, jsk:Suspension))
  FILTER NOT EXISTS { ?indispo jsk:dateFinIndispo ?dateFin }
  OPTIONAL { ?indispo jsk:nombreMatchsSuspension ?nbMatchs . }
}
ORDER BY ?dateDebut ?nom""",
    },
    "cq10": {
        "code": "CQ10",
        "title": "CQ10 — Bilan disciplinaire agrégé par joueur et couleur de carton",
        "sparql": """PREFIX jsk: <http://www.ummto.dz/ontologies/2026/jsk-football#>
SELECT ?nom ?prenom ?couleur (COUNT(DISTINCT ?c) AS ?totalCartons)
WHERE {
  ?j a jsk:Joueur ;
     jsk:nom ?nom ;
     jsk:prenom ?prenom ;
     jsk:aRecuCarton ?c .
  ?c jsk:couleurCarton ?couleur .
}
GROUP BY ?nom ?prenom ?couleur
ORDER BY ?nom ?couleur""",
    },
    "cq11": {
        "code": "CQ11",
        "title": "CQ11 — Calendrier complet des matchs saison 2025/2026",
        "sparql": """PREFIX jsk: <http://www.ummto.dz/ontologies/2026/jsk-football#>
SELECT DISTINCT ?m ?dateMatch ?domNom ?extNom ?compNom ?scoreDom ?scoreExt
WHERE {
  ?m a jsk:Match ;
     jsk:saison ?saison ;
     jsk:dateMatch ?dateMatch ;
     jsk:equipeDomicile ?dom ;
     jsk:equipeExterieure ?ext .
  ?dom jsk:nomEquipe ?domNom .
  ?ext jsk:nomEquipe ?extNom .
  OPTIONAL {
    ?m jsk:faitPartieDe ?comp .
    ?comp jsk:nomCompetition ?compNom .
  }
  OPTIONAL { ?m jsk:scoreDomicile ?scoreDom ; jsk:scoreExterieur ?scoreExt . }
  FILTER(?saison = "2025/2026")
}
ORDER BY ?dateMatch""",
    },
    "cq12": {
        "code": "CQ12",
        "title": "CQ12 — Joueurs polyvalents (>= 2 postes) et matchs officiels disputés",
        "sparql": """PREFIX jsk: <http://www.ummto.dz/ontologies/2026/jsk-football#>
SELECT ?prenom ?nom (COUNT(DISTINCT ?p) AS ?nbPostes) (COUNT(DISTINCT ?m) AS ?nbMatchsOfficiels)
WHERE {
  ?j a jsk:Joueur ;
     jsk:prenom ?prenom ;
     jsk:nom ?nom ;
     jsk:joueAu ?p ;
     jsk:participeAMatch ?m .
  ?m a jsk:MatchOfficiel .
}
GROUP BY ?prenom ?nom
HAVING (COUNT(DISTINCT ?p) >= 2)
ORDER BY DESC(?nbPostes) ?nom""",
    },
}

CQ1_EQUIPES_ENTRAINEUR_QUERY = COMPETENCY_QUERIES["cq1"]["sparql"]
CQ5_TEMPORAL_CONFLICTS_QUERY = COMPETENCY_QUERIES["cq5"]["sparql"]
CQ6_LINEUP_ELIGIBILITY_QUERY = COMPETENCY_QUERIES["cq6"]["sparql"]
CQ9_INCOMPLETE_INDISPO_QUERY = COMPETENCY_QUERIES["cq9"]["sparql"]

FEDERATED_WIKIDATA_STADE_QUERY = """PREFIX jsk: <http://www.ummto.dz/ontologies/2026/jsk-football#>
PREFIX owl: <http://www.w3.org/2002/07/owl#>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>

SELECT ?nomLocal ?capaciteLocale ?entiteWikidata ?coordonneesGPS ?imageWikimedia
WHERE {
  jsk:Stade_1 jsk:nomStade ?nomLocal ;
              jsk:capacite ?capaciteLocale ;
              owl:sameAs ?entiteWikidata .
  FILTER(STRSTARTS(STR(?entiteWikidata), "http://www.wikidata.org/entity/"))

  SERVICE <https://query.wikidata.org/sparql> {
    OPTIONAL { ?entiteWikidata wdt:P625 ?coordonneesGPS . }
    OPTIONAL { ?entiteWikidata wdt:P18  ?imageWikimedia . }
  }
}"""


def build_workbench_html() -> str:
    """Génère le Workbench HTML avec les 12 requêtes CQ1..CQ12 synchronisées."""
    options_html = "\n".join(
        f'      <option value="{html.escape(key)}">{html.escape(entry["title"])}</option>'
        for key, entry in COMPETENCY_QUERIES.items()
    )
    presets_json = json.dumps(
        {key: entry["sparql"] for key, entry in COMPETENCY_QUERIES.items()},
        ensure_ascii=False,
        indent=2,
    ).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="UTF-8">
  <title>JSK Semantic Endpoint — SPARQL 1.1 Workbench</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; max-width: 1080px; margin: 2rem auto; padding: 0 1.5rem; color: #1a1a1a; background: #fafafa; }}
    h1 {{ font-size: 1.45rem; border-bottom: 2px solid #222; padding-bottom: 0.5rem; }}
    .card {{ background: #fff; border: 1px solid #ccc; border-radius: 6px; padding: 1.25rem; margin-bottom: 1.25rem; }}
    textarea {{ width: 100%; height: 260px; font-family: Consolas, monospace; font-size: 0.9rem; padding: 0.75rem; border: 1px solid #bbb; border-radius: 4px; box-sizing: border-box; }}
    button, select {{ padding: 0.55rem 0.95rem; border-radius: 4px; border: 1px solid #333; background: #222; color: #fff; cursor: pointer; font-size: 0.9rem; }}
    select {{ background: #fff; color: #222; margin-right: 0.5rem; max-width: 720px; }}
    table {{ width: 100%; border-collapse: collapse; margin-top: 1rem; font-size: 0.88rem; }}
    th, td {{ border: 1px solid #ddd; padding: 0.5rem 0.7rem; text-align: left; }}
    th {{ background: #f2f2f2; }}
    pre {{ background: #f5f5f5; padding: 0.85rem; border-radius: 4px; overflow-x: auto; }}
  </style>
</head>
<body>
  <h1>JS Kabylie (JSK) — Endpoint SPARQL 1.1 Local &amp; Clôture OWL 2 RL</h1>
  <div class="card">
    <label for="preset"><strong>Questions de compétence (CQ1–CQ12) :</strong></label>
    <select id="preset" onchange="loadPreset()">
{options_html}
    </select>
    <button onclick="runQuery()">Exécuter SPARQL</button>
    <p></p>
    <textarea id="query"></textarea>
  </div>
  <div class="card" id="output"><em>Les résultats s'afficheront ici.</em></div>
  <script>
    const presets = {presets_json};
    function loadPreset() {{
      document.getElementById('query').value = presets[document.getElementById('preset').value];
    }}
    async function runQuery() {{
      const q = document.getElementById('query').value;
      const res = await fetch('/sparql?query=' + encodeURIComponent(q), {{
        headers: {{ 'Accept': 'application/sparql-results+json' }}
      }});
      const data = await res.json();
      if (!res.ok) {{
        document.getElementById('output').innerHTML = '<pre>' + JSON.stringify(data, null, 2) + '</pre>';
        return;
      }}
      const vars = data.head.vars;
      let htmlOut = '<table><thead><tr>' + vars.map(v => '<th>' + v + '</th>').join('') + '</tr></thead><tbody>';
      for (const row of data.results.bindings) {{
        htmlOut += '<tr>' + vars.map(v => '<td>' + (row[v] ? row[v].value : '—') + '</td>').join('') + '</tr>';
      }}
      htmlOut += '</tbody></table>';
      document.getElementById('output').innerHTML = htmlOut;
    }}
    loadPreset();
  </script>
</body>
</html>"""


@app.get("/", response_class=HTMLResponse)
def workbench() -> str:
    return build_workbench_html()


def _is_external_uri(term) -> bool:
    s = str(term)
    return s.startswith("http://dbpedia.org/") or s.startswith("http://www.wikidata.org/")


def compute_inferred_breakdown() -> dict[str, int]:
    """Partitionne exactement les nouveaux triplets OWL-RL en 4 catégories disjointes."""
    new_triples = set(REASONED_GRAPH) - set(RAW_GRAPH)
    domain_rdf_type = 0
    domain_object_roles = 0
    sameas_exp = 0
    schema_other = 0
    for s, p, o in new_triples:
        s_str = str(s)
        p_str = str(p)
        if p == OWL.sameAs or _is_external_uri(s) or _is_external_uri(o):
            sameas_exp += 1
        elif p == RDF.type and s_str.startswith(BASE_IRI):
            domain_rdf_type += 1
        elif p_str.startswith(BASE_IRI) and s_str.startswith(BASE_IRI):
            domain_object_roles += 1
        else:
            schema_other += 1
    return {
        "domain_rdf_type_inferences": domain_rdf_type,
        "domain_object_role_inferences": domain_object_roles,
        "sameAs_equality_expansion": sameas_exp,
        "schema_and_metamodel_inferences": schema_other,
    }


@app.get("/stats")
def ontology_stats() -> dict:
    inconsistencies = list(REASONED_GRAPH.subjects(RDF.type, OWL.Nothing))
    same_as_count = sum(
        1 for s, _, _o in RAW_GRAPH.triples((None, OWL.sameAs, None))
        if str(s).startswith(BASE_IRI)
    )
    close_match_count = sum(
        1 for s, _, _o in RAW_GRAPH.triples((None, SKOS.closeMatch, None))
        if str(s).startswith(BASE_IRI)
    )
    return {
        "ontology_iri": "http://www.ummto.dz/ontologies/2026/jsk-football",
        "asserted_triples": len(RAW_GRAPH),
        "reasoned_triples_owlrl": len(REASONED_GRAPH),
        "inferred_new_triples": len(REASONED_GRAPH) - len(RAW_GRAPH),
        "inferred_breakdown": compute_inferred_breakdown(),
        "named_classes": sum(
            1 for s in RAW_GRAPH.subjects(RDF.type, OWL.Class) if str(s).startswith(BASE_IRI)
        ),
        "object_properties": sum(
            1 for s in RAW_GRAPH.subjects(RDF.type, OWL.ObjectProperty) if str(s).startswith(BASE_IRI)
        ),
        "datatype_properties": sum(
            1 for s in RAW_GRAPH.subjects(RDF.type, OWL.DatatypeProperty) if str(s).startswith(BASE_IRI)
        ),
        "named_individuals": sum(
            1 for s in RAW_GRAPH.subjects(RDF.type, OWL.NamedIndividual) if str(s).startswith(BASE_IRI)
        ),
        "external_linked_data_sameAs": same_as_count,
        "external_linked_data_closeMatch": close_match_count,
        "external_linked_data_total": same_as_count + close_match_count,
        "consistent": len(inconsistencies) == 0,
        "owl_nothing_instances": [str(x) for x in inconsistencies],
    }


def _run_sparql_query(target_graph: Graph, query_str: str, timeout_s: float = FEDERATED_TIMEOUT_SECONDS):
    has_service = bool(re.search(r"\bSERVICE\b", query_str, re.IGNORECASE))
    if not has_service:
        return target_graph.query(query_str)

    # Les appels SERVICE dans RDFLib utilisent urlopen sans timeout explicite :
    # on encadre l'exécution dans un thread borné pour éviter un blocage réseau indéfini.
    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(target_graph.query, query_str)
    try:
        return future.result(timeout=timeout_s)
    except FuturesTimeoutError as exc:
        future.cancel()
        raise HTTPException(
            status_code=504,
            detail=f"Délai d'attente dépassé ({timeout_s:.0f}s) lors de l'appel fédéré SERVICE.",
        ) from exc
    except (urllib.error.URLError, urllib.error.HTTPError, OSError) as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Erreur de connexion vers l'endpoint fédéré SERVICE : {exc}",
        ) from exc
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


def execute_sparql(query_str: str, accept: str, reasoned: bool = True) -> Response:
    target_graph = REASONED_GRAPH if reasoned else RAW_GRAPH
    try:
        qres = _run_sparql_query(target_graph, query_str)
    except HTTPException:
        raise
    except (urllib.error.URLError, urllib.error.HTTPError, OSError) as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Erreur réseau lors de l'exécution SPARQL : {exc}",
        ) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"SPARQL syntax/execution error: {exc}") from exc

    if qres.type == "SELECT":
        if "text/csv" in accept:
            buf = io.StringIO()
            writer = csv.writer(buf)
            vars_list = [str(v) for v in qres.vars]
            writer.writerow(vars_list)
            for row in qres:
                writer.writerow([str(row[v]) if row[v] is not None else "" for v in qres.vars])
            return Response(content=buf.getvalue(), media_type="text/csv; charset=utf-8")
        if "xml" in accept:
            return Response(
                content=qres.serialize(format="xml"),
                media_type="application/sparql-results+xml",
            )
        return Response(
            content=qres.serialize(format="json"),
            media_type="application/sparql-results+json",
        )
    elif qres.type == "ASK":
        return JSONResponse({"head": {}, "boolean": bool(qres.askAnswer)})
    else:
        out_fmt = "xml" if "rdf+xml" in accept else "turtle"
        mime = "application/rdf+xml" if out_fmt == "xml" else "text/turtle"
        return Response(content=qres.graph.serialize(format=out_fmt), media_type=mime)


@app.get("/sparql")
def sparql_get(
    request: Request,
    query: str = Query(..., description="SPARQL 1.1 query string"),
    reasoned: bool = Query(True, description="Query OWL-RL reasoned graph (True) or raw graph (False)"),
) -> Response:
    accept = request.headers.get("accept", "application/sparql-results+json")
    return execute_sparql(query, accept, reasoned=reasoned)


@app.post("/sparql")
async def sparql_post(
    request: Request,
    query: Optional[str] = Query(None),
    reasoned: bool = Query(True),
) -> Response:
    content_type = request.headers.get("content-type", "")
    accept = request.headers.get("accept", "application/sparql-results+json")
    if query:
        q_str = query
    elif "application/sparql-query" in content_type:
        body = await request.body()
        q_str = body.decode("utf-8")
    else:
        form = await request.form()
        q_str = str(form.get("query", ""))
    if not q_str.strip():
        raise HTTPException(status_code=400, detail="Missing SPARQL query.")
    return execute_sparql(q_str, accept, reasoned=reasoned)


@app.get("/conflicts")
def detect_conflicts() -> dict:
    confirmed = []
    estimated = []
    incomplete = []
    for r in REASONED_GRAPH.query(CQ5_TEMPORAL_CONFLICTS_QUERY):
        statut_conflit = str(r.statutConflit)
        entry = {
            "joueur_uri": str(r.joueur),
            "joueur": f"{r.prenom} {r.nom}",
            "match_uri": str(r.match),
            "date_match": str(r.dateMatch),
            "indisponibilite_uri": str(r.indispo),
            "nature_conflit": str(r.typeIndispo).split("#")[-1],
            "date_debut_indispo": str(r.dateDebut),
            "date_fin_indispo": str(r.dateFin) if r.dateFin is not None else None,
            "statut_date_fin": str(r.statutDateFin) if r.statutDateFin is not None else None,
            "statut_suivi": str(r.statutSuivi),
            "statut_conflit": statut_conflit,
        }
        if statut_conflit == "CONFLIT_CONFIRME":
            confirmed.append(entry)
        elif statut_conflit == "CONFLIT_ESTIME":
            entry["detail"] = (
                "Date de fin prévisionnelle (statutDateFin = Estimee) : conflit potentiel à confirmer médicalement."
            )
            estimated.append(entry)
        else:
            entry["detail"] = (
                "Donnée temporelle incomplète : dateFinIndispo absente "
                "(conflit non confirmé automatiquement ; vérification manuelle requise)."
            )
            incomplete.append(entry)
    return {
        "conflict_count": len(confirmed),
        "conflicts": confirmed,
        "estimated_count": len(estimated),
        "estimated_conflicts": estimated,
        "incomplete_count": len(incomplete),
        "incomplete_data": incomplete,
    }


@app.get("/recommend-lineup")
def recommend_available_players(
    poste: Optional[str] = Query(None, description="Code poste optionnel: GB, DEF, MIL, ATT"),
    match_id: str = Query("Match_4", description="Identifiant local du match cible (ex: Match_4)"),
) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_]+", match_id):
        raise HTTPException(status_code=400, detail="Identifiant de match invalide.")
    filter_clause = ""
    poste_norm: Optional[str] = None
    if poste is not None:
        poste_norm = poste.upper()
        if poste_norm not in {"GB", "DEF", "MIL", "ATT"}:
            raise HTTPException(status_code=400, detail="Code poste invalide (attendu: GB, DEF, MIL, ATT).")
        filter_clause = f'FILTER(?codePoste = "{poste_norm}")'

    match_date_rows = list(REASONED_GRAPH.query(
        f"PREFIX jsk: <{BASE_IRI}> SELECT ?d WHERE {{ jsk:{match_id} jsk:dateMatch ?d . }}"
    ))
    if not match_date_rows:
        raise HTTPException(status_code=404, detail=f"Match introuvable: jsk:{match_id}")
    date_match = str(match_date_rows[0].d)

    # Joueurs éligibles sans aucune indisponibilité (confirmée, estimée ou active sans fin) couvrant dateMatch
    q_eligible = f"""
    PREFIX jsk: <http://www.ummto.dz/ontologies/2026/jsk-football#>
    SELECT DISTINCT ?joueur ?prenom ?nom ?maillot ?codePoste ?libellePoste ?dateMatch
    WHERE {{
      BIND(jsk:{match_id} AS ?match)
      ?match jsk:dateMatch ?dateMatch ;
             jsk:opposeEquipe jsk:EquipeSenior_JSK .
      ?joueur a jsk:Joueur ;
              jsk:appartientAEquipe jsk:EquipeSenior_JSK ;
              jsk:prenom ?prenom ; jsk:nom ?nom ;
              jsk:numeroMaillot ?maillot ;
              jsk:joueAu ?poste .
      ?poste jsk:codePoste ?codePoste ; jsk:libellePoste ?libellePoste .
      FILTER NOT EXISTS {{
        ?joueur jsk:subitIndisponibilite ?ind1 .
        ?ind1 a ?t1 ; jsk:dateDebutIndispo ?dDeb1 ; jsk:dateFinIndispo ?dFin1 .
        FILTER(?t1 IN (jsk:Blessure, jsk:Suspension))
        FILTER(?dateMatch >= ?dDeb1 && ?dateMatch <= ?dFin1)
      }}
      FILTER NOT EXISTS {{
        ?joueur jsk:subitIndisponibilite ?ind2 .
        ?ind2 a ?t2 ; jsk:dateDebutIndispo ?dDeb2 ; jsk:estActive ?act2 .
        FILTER(?t2 IN (jsk:Blessure, jsk:Suspension))
        FILTER(?act2 = true)
        FILTER NOT EXISTS {{ ?ind2 jsk:dateFinIndispo ?anyFin }}
        FILTER(?dateMatch >= ?dDeb2)
      }}
      FILTER(STRSTARTS(STR(?joueur), "http://www.ummto.dz/ontologies/2026/jsk-football#"))
      {filter_clause}
    }}
    ORDER BY ?codePoste ?maillot
    """
    rec_by_player: dict[str, dict] = {}
    for r in REASONED_GRAPH.query(q_eligible):
        j_uri = str(r.joueur)
        cp = str(r.codePoste)
        lp = str(r.libellePoste)
        if j_uri not in rec_by_player:
            rec_by_player[j_uri] = {
                "joueur_uri": j_uri,
                "nom_complet": f"{r.prenom} {r.nom}",
                "numero_maillot": int(r.maillot),
                "code_poste": cp,
                "libelle_poste": lp,
                "postes": [cp],
            }
        elif cp not in rec_by_player[j_uri]["postes"]:
            rec_by_player[j_uri]["postes"].append(cp)
            rec_by_player[j_uri]["code_poste"] = " / ".join(rec_by_player[j_uri]["postes"])
            rec_by_player[j_uri]["libelle_poste"] += f" / {lp}"
    recs = list(rec_by_player.values())

    # Joueurs couverts par une date de fin ESTIMÉE : non exclus comme certitude, à confirmer médicalement
    q_estimated = f"""
    PREFIX jsk: <http://www.ummto.dz/ontologies/2026/jsk-football#>
    SELECT DISTINCT ?joueur ?prenom ?nom ?maillot ?codePoste
                    ?indispo ?typeIndispo ?dateDebut ?dateFin ?statutSuivi
    WHERE {{
      BIND(jsk:{match_id} AS ?match)
      ?match jsk:dateMatch ?dateMatch ;
             jsk:opposeEquipe jsk:EquipeSenior_JSK .
      ?joueur a jsk:Joueur ;
              jsk:appartientAEquipe jsk:EquipeSenior_JSK ;
              jsk:prenom ?prenom ; jsk:nom ?nom ;
              jsk:numeroMaillot ?maillot ;
              jsk:joueAu ?poste ;
              jsk:subitIndisponibilite ?indispo .
      ?poste jsk:codePoste ?codePoste .
      ?indispo a ?typeIndispo ;
               jsk:dateDebutIndispo ?dateDebut ;
               jsk:dateFinIndispo ?dateFin ;
               jsk:statutDateFin ?stFin ;
               jsk:statutSuivi ?statutSuivi .
      FILTER(?typeIndispo IN (jsk:Blessure, jsk:Suspension))
      FILTER(?stFin = "Estimee")
      FILTER(?dateMatch >= ?dateDebut && ?dateMatch <= ?dateFin)
      FILTER(STRSTARTS(STR(?joueur), "http://www.ummto.dz/ontologies/2026/jsk-football#"))
      {filter_clause}
    }}
    ORDER BY ?maillot ?codePoste
    """
    est_by_key: dict[tuple[str, str], dict] = {}
    for r in REASONED_GRAPH.query(q_estimated):
        key = (str(r.joueur), str(r.indispo))
        cp = str(r.codePoste)
        if key not in est_by_key:
            est_by_key[key] = {
                "joueur_uri": str(r.joueur),
                "nom_complet": f"{r.prenom} {r.nom}",
                "numero_maillot": int(r.maillot),
                "postes": [cp],
                "indisponibilite_uri": str(r.indispo),
                "nature": str(r.typeIndispo).split("#")[-1],
                "date_debut_indispo": str(r.dateDebut),
                "date_fin_estimee": str(r.dateFin),
                "statut_date_fin": "Estimee",
                "statut_suivi": str(r.statutSuivi),
                "detail": "dateFinIndispo prévisionnelle (Estimee) — non exclu comme certitude ; avis médical requis.",
            }
        elif cp not in est_by_key[key]["postes"]:
            est_by_key[key]["postes"].append(cp)
    estimated_list = list(est_by_key.values())

    # Joueurs couverts par une indisponibilité active sans dateFinIndispo (vérification manuelle)
    q_pending = f"""
    PREFIX jsk: <http://www.ummto.dz/ontologies/2026/jsk-football#>
    SELECT DISTINCT ?joueur ?prenom ?nom ?maillot ?codePoste
                    ?indispo ?typeIndispo ?dateDebut ?statutSuivi
    WHERE {{
      BIND(jsk:{match_id} AS ?match)
      ?match jsk:dateMatch ?dateMatch ;
             jsk:opposeEquipe jsk:EquipeSenior_JSK .
      ?joueur a jsk:Joueur ;
              jsk:appartientAEquipe jsk:EquipeSenior_JSK ;
              jsk:prenom ?prenom ; jsk:nom ?nom ;
              jsk:numeroMaillot ?maillot ;
              jsk:joueAu ?poste ;
              jsk:subitIndisponibilite ?indispo .
      ?poste jsk:codePoste ?codePoste .
      ?indispo a ?typeIndispo ;
               jsk:dateDebutIndispo ?dateDebut ;
               jsk:statutSuivi ?statutSuivi ;
               jsk:estActive ?act .
      FILTER(?typeIndispo IN (jsk:Blessure, jsk:Suspension))
      FILTER(?act = true)
      FILTER NOT EXISTS {{ ?indispo jsk:dateFinIndispo ?anyFin }}
      FILTER(?dateMatch >= ?dateDebut)
      FILTER(STRSTARTS(STR(?joueur), "http://www.ummto.dz/ontologies/2026/jsk-football#"))
      {filter_clause}
    }}
    ORDER BY ?maillot ?codePoste
    """
    pending_by_key: dict[tuple[str, str], dict] = {}
    for r in REASONED_GRAPH.query(q_pending):
        key = (str(r.joueur), str(r.indispo))
        cp = str(r.codePoste)
        if key not in pending_by_key:
            pending_by_key[key] = {
                "joueur_uri": str(r.joueur),
                "nom_complet": f"{r.prenom} {r.nom}",
                "numero_maillot": int(r.maillot),
                "postes": [cp],
                "indisponibilite_uri": str(r.indispo),
                "nature": str(r.typeIndispo).split("#")[-1],
                "date_debut_indispo": str(r.dateDebut),
                "statut_date_fin": "Inconnue",
                "statut_suivi": str(r.statutSuivi),
                "detail": "dateFinIndispo absente — vérification manuelle requise avant sélection.",
            }
        elif cp not in pending_by_key[key]["postes"]:
            pending_by_key[key]["postes"].append(cp)
    pending = list(pending_by_key.values())

    return {
        "match_id": match_id,
        "date_match": date_match,
        "poste_filtre": poste_norm,
        "eligible_count": len(recs),
        "recommendations": recs,
        "estimated_confirmation_count": len(estimated_list),
        "estimated_confirmation": estimated_list,
        "pending_verification_count": len(pending),
        "pending_verification": pending,
    }
