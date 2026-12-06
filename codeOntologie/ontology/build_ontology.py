"""Constructeur déterministe (source principale) de l'ontologie OWL 2 DL de la JS Kabylie (JSK).

Génère les sérialisations W3C RDF/XML (``jsk_ontology.owl``) et Turtle
(``jsk_ontology.ttl``), strictement isomorphes, pour Protégé 5.x (HermiT) et
l'endpoint SPARQL 1.1 local (RDFLib + OWL-RL).

Architecture conservée à 25 classes :
  - 25 classes JSK (20 classes de base + 5 classes définies par équivalence)
    et 6 alignements externes (FOAF, DBpedia Ontology, Schema.org)
  - 30 ObjectProperty (15 paires inverses ; 10 fonctionnelles, 10 inv. fonct.)
  - 37 DatatypeProperty (35 fonctionnelles, 2 non fonctionnelles ; inclut
    dateFinIndispo optionnelle 0..1 et statutDateFin Confirmee|Estimee|Inconnue) + 3 externes
  - 28 individus nommés (scénario de référence au 10 mars 2026)
  - 16 liens Linked Open Data vérifiés (15 owl:sameAs + 1 skos:closeMatch)
  - Aucun atome SWRL intégré (swrlb:*) : HermiT ne les supporte pas ;
    la logique temporelle est assurée en SPARQL 1.1 (CQ5 et CQ6).
"""

from pathlib import Path
from rdflib import BNode, Graph, Literal, Namespace, RDF, RDFS, OWL, URIRef, XSD
from rdflib.collection import Collection

BASE_URI = "http://www.ummto.dz/ontologies/2026/jsk-football"
JSK = Namespace(f"{BASE_URI}#")
FOAF = Namespace("http://xmlns.com/foaf/0.1/")
SCHEMA = Namespace("http://schema.org/")
DBO = Namespace("http://dbpedia.org/ontology/")
DBR = Namespace("http://dbpedia.org/resource/")
WD = Namespace("http://www.wikidata.org/entity/")
DCTERMS = Namespace("http://purl.org/dc/terms/")
SKOS = Namespace("http://www.w3.org/2004/02/skos/core#")


def add_disjoint_group(g: Graph, class_uris: list) -> None:
    """Déclare la disjonction mutuelle via AllDisjointClasses et disjointWith."""
    if len(class_uris) < 2:
        return
    bn = BNode()
    g.add((bn, RDF.type, OWL.AllDisjointClasses))
    members = BNode()
    Collection(g, members, class_uris)
    g.add((bn, OWL.members, members))
    for i, c1 in enumerate(class_uris):
        for c2 in class_uris[i + 1 :]:
            g.add((c1, OWL.disjointWith, c2))


def make_union(g: Graph, items: list) -> BNode:
    """Construit une expression anonyme owl:unionOf."""
    cls_bn = BNode()
    lst_bn = BNode()
    Collection(g, lst_bn, items)
    g.add((cls_bn, RDF.type, OWL.Class))
    g.add((cls_bn, OWL.unionOf, lst_bn))
    return cls_bn


def make_intersection(g: Graph, items: list) -> BNode:
    """Construit une expression anonyme owl:intersectionOf."""
    cls_bn = BNode()
    lst_bn = BNode()
    Collection(g, lst_bn, items)
    g.add((cls_bn, RDF.type, OWL.Class))
    g.add((cls_bn, OWL.intersectionOf, lst_bn))
    return cls_bn


def add_partition(g: Graph, parent, children: list) -> None:
    """Déclare une partition complète (sous-classes disjointes et couvrantes)."""
    add_disjoint_group(g, children)
    union_bn = make_union(g, children)
    g.add((parent, OWL.equivalentClass, union_bn))


def make_restriction(
    g: Graph,
    prop,
    some_from=None,
    all_from=None,
    min_card: int | None = None,
    max_card: int | None = None,
    exact_card: int | None = None,
    has_val=None,
) -> BNode:
    """Construit une restriction anonyme OWL (owl:Restriction)."""
    bn = BNode()
    g.add((bn, RDF.type, OWL.Restriction))
    g.add((bn, OWL.onProperty, prop))
    if some_from is not None:
        g.add((bn, OWL.someValuesFrom, some_from))
    if all_from is not None:
        g.add((bn, OWL.allValuesFrom, all_from))
    if min_card is not None:
        g.add((bn, OWL.minCardinality, Literal(min_card, datatype=XSD.nonNegativeInteger)))
    if max_card is not None:
        g.add((bn, OWL.maxCardinality, Literal(max_card, datatype=XSD.nonNegativeInteger)))
    if exact_card is not None:
        g.add((bn, OWL.cardinality, Literal(exact_card, datatype=XSD.nonNegativeInteger)))
    if has_val is not None:
        g.add((bn, OWL.hasValue, has_val))
    return bn


def build_jsk_graph() -> Graph:
    """Construit et retourne le graphe RDF/OWL complet de la JSK."""
    g = Graph()
    g.bind("", JSK)
    g.bind("jsk", JSK)
    g.bind("owl", OWL)
    g.bind("rdf", RDF)
    g.bind("rdfs", RDFS)
    g.bind("xsd", XSD)
    g.bind("foaf", FOAF)
    g.bind("schema", SCHEMA, override=True, replace=True)
    g.bind("dbo", DBO)
    g.bind("dbr", DBR)
    g.bind("wd", WD)
    g.bind("dcterms", DCTERMS)
    g.bind("skos", SKOS)

    # ------------------------------------------------------------------
    # Métadonnées de l'ontologie
    # ------------------------------------------------------------------
    onto_uri = URIRef(BASE_URI)
    g.add((onto_uri, RDF.type, OWL.Ontology))
    g.add((onto_uri, RDFS.label, Literal("Ontologie du Club de Football JS Kabylie (JSK)", lang="fr")))
    g.add((onto_uri, RDFS.label, Literal("JS Kabylie (JSK) Football Club Ontology", lang="en")))
    g.add((
        onto_uri,
        RDFS.comment,
        Literal(
            "Ontologie OWL 2 DL (expressivité ALCHIN(D)) de gestion sportive et "
            "d'interconnexion Linked Open Data pour la Jeunesse Sportive de Kabylie.",
            lang="fr",
        ),
    ))
    g.add((onto_uri, OWL.versionInfo, Literal("2.0.0")))
    g.add((onto_uri, DCTERMS.title, Literal("Ontologie du Club de Football JS Kabylie (JSK)", lang="fr")))
    g.add((onto_uri, DCTERMS.creator, Literal("Belhadj Amar & Tareb Djillali (M2 SII — UMMTO)")))
    g.add((onto_uri, DCTERMS.contributor, Literal("Mme AIT YAKOUB")))

    # ------------------------------------------------------------------
    # 1. Alignements externes (6 classes externes + 3 DatatypeProperty)
    # ------------------------------------------------------------------
    external_classes = [
        FOAF.Person,
        DBO.SoccerClub,
        SCHEMA.SportsTeam,
        DBO.SoccerPlayer,
        SCHEMA.StadiumOrArena,
        DBO.FootballMatch,
    ]
    for ext_cls in external_classes:
        g.add((ext_cls, RDF.type, OWL.Class))

    for ext_dp in (FOAF.familyName, FOAF.givenName, SCHEMA.name):
        g.add((ext_dp, RDF.type, OWL.DatatypeProperty))

    # Propriété d'annotation SKOS pour les correspondances proches (hors identité stricte owl:sameAs)
    g.add((SKOS.closeMatch, RDF.type, OWL.AnnotationProperty))

    # ------------------------------------------------------------------
    # 2. Taxonomie des 25 classes JSK (20 base + 5 définies)
    # ------------------------------------------------------------------
    # 9 classes racines mutuellement disjointes + 11 sous-classes de base = 20
    base_classes_spec = [
        # Racines (9)
        ("Club", OWL.Thing, "Club", "Club", "Entité sportive morale affiliée aux compétitions officielles."),
        ("Personne", OWL.Thing, "Personne", "Person", "Individu intervenant dans l'activité du club."),
        ("Equipe", OWL.Thing, "Équipe", "Team", "Collectif sportif rattaché à un club (Seniors ou Jeunes)."),
        ("Poste", OWL.Thing, "Poste", "Position", "Rôle tactique occupé sur le terrain (GB, DEF, MIL, ATT)."),
        ("Stade", OWL.Thing, "Stade", "Stadium", "Enceinte sportive accueillant les rencontres."),
        ("Competition", OWL.Thing, "Compétition", "Competition", "Épreuve officielle (Championnat ou Coupe)."),
        ("Match", OWL.Thing, "Match", "Match", "Rencontre de football entre deux équipes distinctes."),
        ("EvenementDeMatch", OWL.Thing, "Événement de match", "Match Event", "Fait notable survenu pendant un match."),
        ("Indisponibilite", OWL.Thing, "Indisponibilité", "Unavailability", "Période durant laquelle un joueur est inapte."),
        # Sous-classes de Personne (2)
        ("Joueur", JSK.Personne, "Joueur", "Player", "Footballeur licencié au sein d'une équipe."),
        ("Entraineur", JSK.Personne, "Entraîneur", "Coach", "Technicien chargé de la direction sportive d'une équipe."),
        # Sous-classes d'Equipe (2)
        ("EquipeSenior", JSK.Equipe, "Équipe Senior", "Senior Team", "Équipe fanion évoluant en division professionnelle."),
        ("EquipeJeune", JSK.Equipe, "Équipe Jeune", "Youth Team", "Équipe de formation ou réserve (U21)."),
        # Sous-classes de Match (3)
        ("MatchChampionnat", JSK.Match, "Match de championnat", "League Match", "Rencontre comptant pour le championnat."),
        ("MatchCoupe", JSK.Match, "Match de coupe", "Cup Match", "Rencontre à élimination directe en coupe nationale."),
        ("MatchAmical", JSK.Match, "Match amical", "Friendly Match", "Rencontre de préparation hors compétition officielle."),
        # Sous-classes d'EvenementDeMatch (2)
        ("But", JSK.EvenementDeMatch, "But", "Goal", "But inscrit lors d'un match."),
        ("Carton", JSK.EvenementDeMatch, "Carton", "Card", "Sanction disciplinaire (jaune ou rouge) infligée en match."),
        # Sous-classes d'Indisponibilite (2)
        ("Blessure", JSK.Indisponibilite, "Blessure", "Injury", "Indisponibilité médicale consécutive à une lésion physique."),
        ("Suspension", JSK.Indisponibilite, "Suspension", "Suspension", "Indisponibilité disciplinaire privant de compétition."),
    ]

    for cname, parent, lbl_fr, lbl_en, comment_fr in base_classes_spec:
        uri = JSK[cname]
        g.add((uri, RDF.type, OWL.Class))
        g.add((uri, RDFS.subClassOf, parent))
        g.add((uri, RDFS.label, Literal(lbl_fr, lang="fr")))
        g.add((uri, RDFS.label, Literal(lbl_en, lang="en")))
        g.add((uri, RDFS.comment, Literal(comment_fr, lang="fr")))

    # Alignements hiérarchiques vers schémas externes
    g.add((JSK.Club, RDFS.subClassOf, DBO.SoccerClub))
    g.add((JSK.Personne, RDFS.subClassOf, FOAF.Person))
    g.add((JSK.Equipe, RDFS.subClassOf, SCHEMA.SportsTeam))
    g.add((JSK.Joueur, RDFS.subClassOf, DBO.SoccerPlayer))
    g.add((JSK.Stade, RDFS.subClassOf, SCHEMA.StadiumOrArena))
    g.add((JSK.Match, RDFS.subClassOf, DBO.FootballMatch))

    # 5 classes définies (équivalence OWL)
    defined_classes_spec = [
        ("MatchOfficiel", JSK.Match, "Match officiel", "Official Match", "Match de championnat ou de coupe."),
        ("Buteur", JSK.Joueur, "Buteur", "Goalscorer", "Joueur ayant marqué au moins un but."),
        (
            "IndisponibiliteActive",
            JSK.Indisponibilite,
            "Indisponibilité active",
            "Active Unavailability",
            "Indisponibilité marquée active à la date d'analyse (estActive = true), distincte du statut administratif (statutSuivi) et de la vérification d'intervalle sur un match donné.",
        ),
        (
            "JoueurIndisponible",
            JSK.Joueur,
            "Joueur indisponible",
            "Unavailable Player",
            "Joueur frappé par au moins une indisponibilité active à la date d'analyse (estActive = true).",
        ),
        (
            "JoueurEnConflitSelection",
            JSK.JoueurIndisponible,
            "Joueur en conflit de sélection",
            "Selection Conflict Player",
            "Pré-alerte structurelle OWL 2 DL : joueur activement indisponible convoqué pour un match officiel ; la confirmation temporelle [dateDebutIndispo, dateFinIndispo] sur dateMatch est réalisée par SPARQL (CQ5).",
        ),
    ]
    for cname, parent, lbl_fr, lbl_en, comment_fr in defined_classes_spec:
        uri = JSK[cname]
        g.add((uri, RDF.type, OWL.Class))
        g.add((uri, RDFS.subClassOf, parent))
        g.add((uri, RDFS.label, Literal(lbl_fr, lang="fr")))
        g.add((uri, RDFS.label, Literal(lbl_en, lang="en")))
        g.add((uri, RDFS.comment, Literal(comment_fr, lang="fr")))

    # Disjonctions & Partitions
    add_disjoint_group(
        g,
        [
            JSK.Club,
            JSK.Personne,
            JSK.Equipe,
            JSK.Poste,
            JSK.Stade,
            JSK.Competition,
            JSK.Match,
            JSK.EvenementDeMatch,
            JSK.Indisponibilite,
        ],
    )
    add_disjoint_group(g, [JSK.Joueur, JSK.Entraineur])
    add_disjoint_group(g, [JSK.But, JSK.Carton])
    add_partition(g, JSK.Equipe, [JSK.EquipeSenior, JSK.EquipeJeune])
    add_partition(g, JSK.Match, [JSK.MatchChampionnat, JSK.MatchCoupe, JSK.MatchAmical])
    add_partition(g, JSK.Indisponibilite, [JSK.Blessure, JSK.Suspension])

    # ------------------------------------------------------------------
    # 3. Relations Objets : 15 paires = 30 owl:ObjectProperty
    #    (10 Functional + 10 InverseFunctional + 5 paires N:M)
    # ------------------------------------------------------------------
    # (p_name, inv_name, dom, rng, func_side ['p'|'inv'|None], lbl_p, lbl_inv)
    obj_props = [
        ("possedeEquipe", "appartientAuClub", JSK.Club, JSK.Equipe, "inv", "possède équipe", "appartient au club"),
        ("appartientAEquipe", "aPourJoueur", JSK.Joueur, JSK.Equipe, "p", "appartient à l'équipe", "a pour joueur"),
        ("entraine", "estEntraineePar", JSK.Entraineur, JSK.Equipe, None, "entraîne", "est entraînée par"),
        ("joueAu", "estOccupePar", JSK.Joueur, JSK.Poste, None, "joue au poste", "est occupé par"),
        ("participeAMatch", "aPourParticipant", JSK.Joueur, JSK.Match, None, "participe au match", "a pour participant"),
        ("estConvoquePour", "aPourConvoque", JSK.Joueur, JSK.Match, None, "est convoqué pour", "a pour convoqué"),
        ("seJoueDans", "accueilleMatch", JSK.Match, JSK.Stade, "p", "se joue dans", "accueille match"),
        ("faitPartieDe", "inclutMatch", JSK.Match, JSK.Competition, "p", "fait partie de", "inclut match"),
        ("opposeEquipe", "joue", JSK.Match, JSK.Equipe, None, "oppose équipe", "joue"),
        ("equipeDomicile", "joueADomicile", JSK.Match, JSK.Equipe, "p", "a pour équipe à domicile", "joue à domicile"),
        ("equipeExterieure", "joueALExterieur", JSK.Match, JSK.Equipe, "p", "a pour équipe à l'extérieur", "joue à l'extérieur"),
        ("seProduitDans", "aPourEvenement", JSK.EvenementDeMatch, JSK.Match, "p", "se produit dans", "a pour événement"),
        ("estMarquePar", "aMarque", JSK.But, JSK.Joueur, "p", "est marqué par", "a marqué"),
        ("estRecuPar", "aRecuCarton", JSK.Carton, JSK.Joueur, "p", "est reçu par", "a reçu carton"),
        ("affecteJoueur", "subitIndisponibilite", JSK.Indisponibilite, JSK.Joueur, "p", "affecte joueur", "subit indisponibilité"),
    ]

    for p_name, inv_name, dom, rng, func_side, lbl_p, lbl_inv in obj_props:
        p, inv = JSK[p_name], JSK[inv_name]
        g.add((p, RDF.type, OWL.ObjectProperty))
        g.add((inv, RDF.type, OWL.ObjectProperty))
        g.add((p, RDFS.domain, dom))
        g.add((p, RDFS.range, rng))
        g.add((inv, RDFS.domain, rng))
        g.add((inv, RDFS.range, dom))
        g.add((p, OWL.inverseOf, inv))
        g.add((p, RDFS.label, Literal(lbl_p, lang="fr")))
        g.add((inv, RDFS.label, Literal(lbl_inv, lang="fr")))
        if func_side == "p":
            g.add((p, RDF.type, OWL.FunctionalProperty))
            g.add((inv, RDF.type, OWL.InverseFunctionalProperty))
        elif func_side == "inv":
            g.add((inv, RDF.type, OWL.FunctionalProperty))
            g.add((p, RDF.type, OWL.InverseFunctionalProperty))

    # Hiérarchie de rôles (H) et disjonction domicile/extérieur
    g.add((JSK.equipeDomicile, RDFS.subPropertyOf, JSK.opposeEquipe))
    g.add((JSK.equipeExterieure, RDFS.subPropertyOf, JSK.opposeEquipe))
    g.add((JSK.joueADomicile, RDFS.subPropertyOf, JSK.joue))
    g.add((JSK.joueALExterieur, RDFS.subPropertyOf, JSK.joue))
    g.add((JSK.equipeDomicile, OWL.propertyDisjointWith, JSK.equipeExterieure))

    # ------------------------------------------------------------------
    # 4. Propriétés de données : 37 owl:DatatypeProperty (35 func, 2 non-func)
    # ------------------------------------------------------------------
    # (dp_name, domain, range, is_func, lbl_fr)
    data_props = [
        # Club (3)
        ("nomClub", JSK.Club, XSD.string, True, "nom du club"),
        ("paysClub", JSK.Club, XSD.string, True, "pays du club"),
        ("couleurs", JSK.Club, XSD.string, False, "couleurs du club"),
        # Personne (4)
        ("nom", JSK.Personne, XSD.string, True, "nom"),
        ("prenom", JSK.Personne, XSD.string, True, "prénom"),
        ("dateNaissance", JSK.Personne, XSD.dateTime, True, "date de naissance"),
        ("nationalite", JSK.Personne, XSD.string, False, "nationalité"),
        # Joueur (4)
        ("numeroMaillot", JSK.Joueur, XSD.integer, True, "numéro de maillot"),
        ("piedFort", JSK.Joueur, XSD.string, True, "pied fort"),
        ("taille", JSK.Joueur, XSD.integer, True, "taille (cm)"),
        ("statutDisponibilite", JSK.Joueur, XSD.string, True, "statut de disponibilité"),
        # Entraineur (1)
        ("diplome", JSK.Entraineur, XSD.string, True, "diplôme d'entraîneur"),
        # Equipe (3)
        ("nomEquipe", JSK.Equipe, XSD.string, True, "nom d'équipe"),
        ("categorie", JSK.Equipe, XSD.string, True, "catégorie"),
        ("division", JSK.Equipe, XSD.string, True, "division"),
        # Poste (2)
        ("codePoste", JSK.Poste, XSD.string, True, "code du poste"),
        ("libellePoste", JSK.Poste, XSD.string, True, "libellé du poste"),
        # Stade (3)
        ("nomStade", JSK.Stade, XSD.string, True, "nom du stade"),
        ("ville", JSK.Stade, XSD.string, True, "ville"),
        ("capacite", JSK.Stade, XSD.integer, True, "capacité"),
        # Competition (2)
        ("nomCompetition", JSK.Competition, XSD.string, True, "nom de la compétition"),
        ("typeCompetition", JSK.Competition, XSD.string, True, "type de compétition"),
        # Match (4)
        ("saison", JSK.Match, XSD.string, True, "saison sportive"),
        ("dateMatch", JSK.Match, XSD.dateTime, True, "date et heure du match"),
        ("scoreDomicile", JSK.Match, XSD.integer, True, "score domicile"),
        ("scoreExterieur", JSK.Match, XSD.integer, True, "score extérieur"),
        # EvenementDeMatch (1)
        ("minuteMatch", JSK.EvenementDeMatch, XSD.integer, True, "minute du match"),
        # But (1)
        ("typeBut", JSK.But, XSD.string, True, "type de but"),
        # Carton (1)
        ("couleurCarton", JSK.Carton, XSD.string, True, "couleur du carton"),
        # Indisponibilite (5)
        ("dateDebutIndispo", JSK.Indisponibilite, XSD.dateTime, True, "date de début d'indisponibilité"),
        ("dateFinIndispo", JSK.Indisponibilite, XSD.dateTime, True, "date de fin d'indisponibilité"),
        ("statutDateFin", JSK.Indisponibilite, XSD.string, True, "statut de la date de fin"),
        ("statutSuivi", JSK.Indisponibilite, XSD.string, True, "statut de suivi"),
        ("estActive", JSK.Indisponibilite, XSD.boolean, True, "indisponibilité active"),
        # Blessure (2)
        ("typeBlessure", JSK.Blessure, XSD.string, True, "type de blessure"),
        ("gravite", JSK.Blessure, XSD.string, True, "gravité"),
        # Suspension (1)
        ("nombreMatchsSuspension", JSK.Suspension, XSD.integer, True, "nombre de matchs de suspension"),
    ]

    for dp_name, dom, rng, is_func, lbl_fr in data_props:
        dp = JSK[dp_name]
        g.add((dp, RDF.type, OWL.DatatypeProperty))
        g.add((dp, RDFS.domain, dom))
        g.add((dp, RDFS.range, rng))
        g.add((dp, RDFS.label, Literal(lbl_fr, lang="fr")))
        if is_func:
            g.add((dp, RDF.type, OWL.FunctionalProperty))

    dp_comments = {
        JSK.dateDebutIndispo: "Date de début effective de la période d'indisponibilité (validité temporelle).",
        JSK.dateFinIndispo: "Date de fin calendaire (confirmée ou estimée selon statutDateFin) ; omise si la date de fin est inconnue (notamment pour une suspension en nombre de matchs sans calendrier complet).",
        JSK.statutDateFin: "Nature de dateFinIndispo : Confirmee (clôture ou date certaine), Estimee (prévision médicale indicative) ou Inconnue (absence de dateFinIndispo).",
        JSK.statutSuivi: "Statut administratif ou clinique de suivi (En soins, En cours, Clôturée), distinct de la validité temporelle d'intervalle.",
        JSK.estActive: "Indicateur booléen d'état actif à la date de référence (10 mars 2026) pour la classification OWL 2 DL IndisponibiliteActive ; ne remplace pas la comparaison temporelle avec dateMatch.",
    }
    for dp_uri, cmt in dp_comments.items():
        g.add((dp_uri, RDFS.comment, Literal(cmt, lang="fr")))

    # ------------------------------------------------------------------
    # 5. Définitions équivalentes des 5 classes d'inférence
    # ------------------------------------------------------------------
    # 1) MatchOfficiel ≡ MatchChampionnat ⊔ MatchCoupe
    g.add((JSK.MatchOfficiel, OWL.equivalentClass, make_union(g, [JSK.MatchChampionnat, JSK.MatchCoupe])))

    # 2) Buteur ≡ Joueur ⊓ ∃aMarque.But
    g.add((
        JSK.Buteur,
        OWL.equivalentClass,
        make_intersection(g, [JSK.Joueur, make_restriction(g, JSK.aMarque, some_from=JSK.But)]),
    ))

    # 3) IndisponibiliteActive ≡ Indisponibilite ⊓ (estActive value true)
    g.add((
        JSK.IndisponibiliteActive,
        OWL.equivalentClass,
        make_intersection(
            g,
            [
                JSK.Indisponibilite,
                make_restriction(g, JSK.estActive, has_val=Literal(True, datatype=XSD.boolean)),
            ],
        ),
    ))

    # 4) JoueurIndisponible ≡ Joueur ⊓ ∃subitIndisponibilite.IndisponibiliteActive
    g.add((
        JSK.JoueurIndisponible,
        OWL.equivalentClass,
        make_intersection(
            g,
            [JSK.Joueur, make_restriction(g, JSK.subitIndisponibilite, some_from=JSK.IndisponibiliteActive)],
        ),
    ))

    # 5) JoueurEnConflitSelection ≡ JoueurIndisponible ⊓ ∃estConvoquePour.MatchOfficiel
    g.add((
        JSK.JoueurEnConflitSelection,
        OWL.equivalentClass,
        make_intersection(
            g,
            [JSK.JoueurIndisponible, make_restriction(g, JSK.estConvoquePour, some_from=JSK.MatchOfficiel)],
        ),
    ))

    # ------------------------------------------------------------------
    # 6. Restrictions locales (TBox : cardinalités & existential/universal)
    # ------------------------------------------------------------------
    class_restrictions = [
        # Club
        (JSK.Club, JSK.possedeEquipe, {"some_from": JSK.Equipe}),
        (JSK.Club, JSK.nomClub, {"exact_card": 1}),
        (JSK.Club, JSK.paysClub, {"exact_card": 1}),
        (JSK.Club, JSK.couleurs, {"min_card": 1}),
        # Personne
        (JSK.Personne, JSK.nom, {"exact_card": 1}),
        (JSK.Personne, JSK.prenom, {"exact_card": 1}),
        (JSK.Personne, JSK.dateNaissance, {"exact_card": 1}),
        (JSK.Personne, JSK.nationalite, {"min_card": 1}),
        # Joueur
        (JSK.Joueur, JSK.appartientAEquipe, {"some_from": JSK.Equipe}),
        (JSK.Joueur, JSK.appartientAEquipe, {"exact_card": 1}),
        (JSK.Joueur, JSK.joueAu, {"some_from": JSK.Poste}),
        (JSK.Joueur, JSK.numeroMaillot, {"exact_card": 1}),
        (JSK.Joueur, JSK.piedFort, {"exact_card": 1}),
        (JSK.Joueur, JSK.taille, {"exact_card": 1}),
        (JSK.Joueur, JSK.statutDisponibilite, {"exact_card": 1}),
        # Entraineur
        (JSK.Entraineur, JSK.entraine, {"some_from": JSK.Equipe}),
        (JSK.Entraineur, JSK.diplome, {"exact_card": 1}),
        # Equipe
        (JSK.Equipe, JSK.appartientAuClub, {"some_from": JSK.Club}),
        (JSK.Equipe, JSK.appartientAuClub, {"exact_card": 1}),
        (JSK.Equipe, JSK.nomEquipe, {"exact_card": 1}),
        (JSK.Equipe, JSK.categorie, {"exact_card": 1}),
        (JSK.Equipe, JSK.division, {"exact_card": 1}),
        # Poste
        (JSK.Poste, JSK.codePoste, {"exact_card": 1}),
        (JSK.Poste, JSK.libellePoste, {"exact_card": 1}),
        # Stade
        (JSK.Stade, JSK.nomStade, {"exact_card": 1}),
        (JSK.Stade, JSK.ville, {"exact_card": 1}),
        (JSK.Stade, JSK.capacite, {"exact_card": 1}),
        # Competition
        (JSK.Competition, JSK.nomCompetition, {"exact_card": 1}),
        (JSK.Competition, JSK.typeCompetition, {"exact_card": 1}),
        # Match & MatchOfficiel
        (JSK.Match, JSK.equipeDomicile, {"some_from": JSK.Equipe}),
        (JSK.Match, JSK.equipeDomicile, {"exact_card": 1}),
        (JSK.Match, JSK.equipeExterieure, {"some_from": JSK.Equipe}),
        (JSK.Match, JSK.equipeExterieure, {"exact_card": 1}),
        (JSK.Match, JSK.opposeEquipe, {"exact_card": 2}),
        (JSK.Match, JSK.seJoueDans, {"some_from": JSK.Stade}),
        (JSK.Match, JSK.seJoueDans, {"exact_card": 1}),
        (JSK.Match, JSK.saison, {"exact_card": 1}),
        (JSK.Match, JSK.dateMatch, {"exact_card": 1}),
        (JSK.MatchOfficiel, JSK.faitPartieDe, {"some_from": JSK.Competition}),
        (JSK.MatchOfficiel, JSK.faitPartieDe, {"exact_card": 1}),
        # EvenementDeMatch, But, Carton
        (JSK.EvenementDeMatch, JSK.seProduitDans, {"some_from": JSK.Match}),
        (JSK.EvenementDeMatch, JSK.seProduitDans, {"exact_card": 1}),
        (JSK.EvenementDeMatch, JSK.minuteMatch, {"exact_card": 1}),
        (JSK.But, JSK.estMarquePar, {"some_from": JSK.Joueur}),
        (JSK.But, JSK.estMarquePar, {"exact_card": 1}),
        (JSK.But, JSK.typeBut, {"exact_card": 1}),
        (JSK.Carton, JSK.estRecuPar, {"some_from": JSK.Joueur}),
        (JSK.Carton, JSK.estRecuPar, {"exact_card": 1}),
        (JSK.Carton, JSK.couleurCarton, {"exact_card": 1}),
        # Indisponibilite, Blessure, Suspension
        (JSK.Indisponibilite, JSK.affecteJoueur, {"some_from": JSK.Joueur}),
        (JSK.Indisponibilite, JSK.affecteJoueur, {"exact_card": 1}),
        (JSK.Indisponibilite, JSK.dateDebutIndispo, {"exact_card": 1}),
        (JSK.Indisponibilite, JSK.dateFinIndispo, {"max_card": 1}),
        (JSK.Indisponibilite, JSK.statutDateFin, {"exact_card": 1}),
        (JSK.Indisponibilite, JSK.statutSuivi, {"exact_card": 1}),
        (JSK.Indisponibilite, JSK.estActive, {"exact_card": 1}),
        (JSK.Blessure, JSK.typeBlessure, {"exact_card": 1}),
        (JSK.Blessure, JSK.gravite, {"exact_card": 1}),
        (JSK.Suspension, JSK.nombreMatchsSuspension, {"exact_card": 1}),
    ]
    for cls, prop, kwargs in class_restrictions:
        g.add((cls, RDFS.subClassOf, make_restriction(g, prop, **kwargs)))

    # ------------------------------------------------------------------
    # 7. Individus nommés (28) & Liens Linked Open Data (15 owl:sameAs + 1 skos:closeMatch)
    # ------------------------------------------------------------------
    individuals = []

    def new_ind(local_id: str, cls_uri, label_fr: str):
        uri = JSK[local_id]
        g.add((uri, RDF.type, OWL.NamedIndividual))
        g.add((uri, RDF.type, cls_uri))
        g.add((uri, RDFS.label, Literal(label_fr, lang="fr")))
        individuals.append(uri)
        return uri

    def dt(iso_z: str) -> Literal:
        return Literal(iso_z, datatype=XSD.dateTime)

    # --- Clubs (2) ---
    jsk = new_ind("JSK", JSK.Club, "JS Kabylie")
    g.add((jsk, JSK.nomClub, Literal("Jeunesse Sportive de Kabylie", datatype=XSD.string)))
    g.add((jsk, SCHEMA.name, Literal("JS Kabylie", datatype=XSD.string)))
    g.add((jsk, JSK.paysClub, Literal("Algérie", datatype=XSD.string)))
    g.add((jsk, JSK.couleurs, Literal("Jaune", datatype=XSD.string)))
    g.add((jsk, JSK.couleurs, Literal("Vert", datatype=XSD.string)))
    g.add((jsk, OWL.sameAs, DBR.JS_Kabylie))
    g.add((jsk, OWL.sameAs, WD.Q862218))

    mca = new_ind("ClubAdverse_1", JSK.Club, "MC Alger")
    g.add((mca, JSK.nomClub, Literal("Mouloudia Club d'Alger", datatype=XSD.string)))
    g.add((mca, SCHEMA.name, Literal("MC Alger", datatype=XSD.string)))
    g.add((mca, JSK.paysClub, Literal("Algérie", datatype=XSD.string)))
    g.add((mca, JSK.couleurs, Literal("Rouge", datatype=XSD.string)))
    g.add((mca, JSK.couleurs, Literal("Vert", datatype=XSD.string)))
    g.add((mca, OWL.sameAs, DBR.MC_Alger))
    g.add((mca, OWL.sameAs, WD.Q1044640))

    # --- Équipes (3) ---
    eq_jsk = new_ind("EquipeSenior_JSK", JSK.EquipeSenior, "JSK Senior")
    g.add((eq_jsk, JSK.nomEquipe, Literal("JS Kabylie Senior", datatype=XSD.string)))
    g.add((eq_jsk, SCHEMA.name, Literal("JS Kabylie Senior", datatype=XSD.string)))
    g.add((eq_jsk, JSK.categorie, Literal("Senior", datatype=XSD.string)))
    g.add((eq_jsk, JSK.division, Literal("Ligue 1 Mobilis", datatype=XSD.string)))
    g.add((jsk, JSK.possedeEquipe, eq_jsk))

    eq_u21 = new_ind("EquipeJeune_JSK", JSK.EquipeJeune, "JSK U21")
    g.add((eq_u21, JSK.nomEquipe, Literal("JS Kabylie U21", datatype=XSD.string)))
    g.add((eq_u21, SCHEMA.name, Literal("JS Kabylie U21", datatype=XSD.string)))
    g.add((eq_u21, JSK.categorie, Literal("Jeune U21", datatype=XSD.string)))
    g.add((eq_u21, JSK.division, Literal("Ligue 1 Mobilis U21", datatype=XSD.string)))
    g.add((jsk, JSK.possedeEquipe, eq_u21))

    eq_mca = new_ind("EquipeSenior_MCA", JSK.EquipeSenior, "MC Alger Senior")
    g.add((eq_mca, JSK.nomEquipe, Literal("MC Alger Senior", datatype=XSD.string)))
    g.add((eq_mca, SCHEMA.name, Literal("MC Alger Senior", datatype=XSD.string)))
    g.add((eq_mca, JSK.categorie, Literal("Senior", datatype=XSD.string)))
    g.add((eq_mca, JSK.division, Literal("Ligue 1 Mobilis", datatype=XSD.string)))
    g.add((mca, JSK.possedeEquipe, eq_mca))

    # --- Postes (4) ---
    p_gb = new_ind("Poste_Gardien", JSK.Poste, "Gardien de but")
    g.add((p_gb, JSK.codePoste, Literal("GB", datatype=XSD.string)))
    g.add((p_gb, JSK.libellePoste, Literal("Gardien de but", datatype=XSD.string)))

    p_def = new_ind("Poste_Defenseur", JSK.Poste, "Défenseur")
    g.add((p_def, JSK.codePoste, Literal("DEF", datatype=XSD.string)))
    g.add((p_def, JSK.libellePoste, Literal("Défenseur", datatype=XSD.string)))

    p_mil = new_ind("Poste_Milieu", JSK.Poste, "Milieu de terrain")
    g.add((p_mil, JSK.codePoste, Literal("MIL", datatype=XSD.string)))
    g.add((p_mil, JSK.libellePoste, Literal("Milieu de terrain", datatype=XSD.string)))

    p_att = new_ind("Poste_Attaquant", JSK.Poste, "Attaquant")
    g.add((p_att, JSK.codePoste, Literal("ATT", datatype=XSD.string)))
    g.add((p_att, JSK.libellePoste, Literal("Attaquant", datatype=XSD.string)))

    # --- Entraîneur (1) ---
    c1 = new_ind("Entraineur_1", JSK.Entraineur, "Karim Belhocine")
    g.add((c1, JSK.nom, Literal("Belhocine", datatype=XSD.string)))
    g.add((c1, JSK.prenom, Literal("Karim", datatype=XSD.string)))
    g.add((c1, FOAF.familyName, Literal("Belhocine", datatype=XSD.string)))
    g.add((c1, FOAF.givenName, Literal("Karim", datatype=XSD.string)))
    g.add((c1, JSK.dateNaissance, dt("1978-04-02T00:00:00Z")))
    g.add((c1, JSK.nationalite, Literal("Algérienne", datatype=XSD.string)))
    g.add((c1, JSK.nationalite, Literal("Française", datatype=XSD.string)))
    g.add((c1, JSK.diplome, Literal("UEFA Pro", datatype=XSD.string)))
    g.add((c1, JSK.entraine, eq_jsk))
    g.add((c1, OWL.sameAs, DBR.Karim_Belhocine))
    g.add((c1, OWL.sameAs, WD.Q2681117))

    # --- Joueurs (4) ---
    j1 = new_ind("Joueur_1", JSK.Joueur, "Arthur Bada")
    g.add((j1, JSK.nom, Literal("Bada", datatype=XSD.string)))
    g.add((j1, JSK.prenom, Literal("Arthur", datatype=XSD.string)))
    g.add((j1, FOAF.familyName, Literal("Bada", datatype=XSD.string)))
    g.add((j1, FOAF.givenName, Literal("Arthur", datatype=XSD.string)))
    g.add((j1, JSK.dateNaissance, dt("2003-04-17T00:00:00Z")))
    g.add((j1, JSK.nationalite, Literal("Ivoirienne", datatype=XSD.string)))
    g.add((j1, JSK.numeroMaillot, Literal(14, datatype=XSD.integer)))
    g.add((j1, JSK.piedFort, Literal("Droit", datatype=XSD.string)))
    g.add((j1, JSK.taille, Literal(184, datatype=XSD.integer)))
    g.add((j1, JSK.statutDisponibilite, Literal("Suspendu", datatype=XSD.string)))
    g.add((j1, JSK.appartientAEquipe, eq_jsk))
    g.add((j1, JSK.joueAu, p_mil))
    g.add((j1, JSK.joueAu, p_def))

    j2 = new_ind("Joueur_2", JSK.Joueur, "Alexis Guendouz")
    g.add((j2, JSK.nom, Literal("Guendouz", datatype=XSD.string)))
    g.add((j2, JSK.prenom, Literal("Alexis", datatype=XSD.string)))
    g.add((j2, FOAF.familyName, Literal("Guendouz", datatype=XSD.string)))
    g.add((j2, FOAF.givenName, Literal("Alexis", datatype=XSD.string)))
    g.add((j2, JSK.dateNaissance, dt("1996-01-26T00:00:00Z")))
    g.add((j2, JSK.nationalite, Literal("Algérienne", datatype=XSD.string)))
    g.add((j2, JSK.nationalite, Literal("Française", datatype=XSD.string)))
    g.add((j2, JSK.numeroMaillot, Literal(16, datatype=XSD.integer)))
    g.add((j2, JSK.piedFort, Literal("Droit", datatype=XSD.string)))
    g.add((j2, JSK.taille, Literal(190, datatype=XSD.integer)))
    g.add((j2, JSK.statutDisponibilite, Literal("Blessé", datatype=XSD.string)))
    g.add((j2, JSK.appartientAEquipe, eq_jsk))
    g.add((j2, JSK.joueAu, p_gb))
    g.add((j2, OWL.sameAs, DBR.Alexis_Guendouz))
    g.add((j2, OWL.sameAs, WD.Q97349137))

    j3 = new_ind("Joueur_3", JSK.Joueur, "Redouane Berkane")
    g.add((j3, JSK.nom, Literal("Berkane", datatype=XSD.string)))
    g.add((j3, JSK.prenom, Literal("Redouane", datatype=XSD.string)))
    g.add((j3, FOAF.familyName, Literal("Berkane", datatype=XSD.string)))
    g.add((j3, FOAF.givenName, Literal("Redouane", datatype=XSD.string)))
    g.add((j3, JSK.dateNaissance, dt("2003-07-07T00:00:00Z")))
    g.add((j3, JSK.nationalite, Literal("Algérienne", datatype=XSD.string)))
    g.add((j3, JSK.numeroMaillot, Literal(9, datatype=XSD.integer)))
    g.add((j3, JSK.piedFort, Literal("Droit", datatype=XSD.string)))
    g.add((j3, JSK.taille, Literal(188, datatype=XSD.integer)))
    g.add((j3, JSK.statutDisponibilite, Literal("Disponible", datatype=XSD.string)))
    g.add((j3, JSK.appartientAEquipe, eq_jsk))
    g.add((j3, JSK.joueAu, p_att))

    j4 = new_ind("Joueur_4", JSK.Joueur, "Mohamed Amine Madani")
    g.add((j4, JSK.nom, Literal("Madani", datatype=XSD.string)))
    g.add((j4, JSK.prenom, Literal("Mohamed Amine", datatype=XSD.string)))
    g.add((j4, FOAF.familyName, Literal("Madani", datatype=XSD.string)))
    g.add((j4, FOAF.givenName, Literal("Mohamed Amine", datatype=XSD.string)))
    g.add((j4, JSK.dateNaissance, dt("1992-03-20T00:00:00Z")))
    g.add((j4, JSK.nationalite, Literal("Algérienne", datatype=XSD.string)))
    g.add((j4, JSK.numeroMaillot, Literal(5, datatype=XSD.integer)))
    g.add((j4, JSK.piedFort, Literal("Droit", datatype=XSD.string)))
    g.add((j4, JSK.taille, Literal(187, datatype=XSD.integer)))
    g.add((j4, JSK.statutDisponibilite, Literal("Disponible", datatype=XSD.string)))
    g.add((j4, JSK.appartientAEquipe, eq_jsk))
    g.add((j4, JSK.joueAu, p_def))

    # --- Stades (2) ---
    stade1 = new_ind("Stade_1", JSK.Stade, "Stade Hocine Aït Ahmed")
    g.add((stade1, JSK.nomStade, Literal("Stade Hocine Aït Ahmed", datatype=XSD.string)))
    g.add((stade1, SCHEMA.name, Literal("Stade Hocine Aït Ahmed", datatype=XSD.string)))
    g.add((stade1, JSK.ville, Literal("Tizi Ouzou", datatype=XSD.string)))
    g.add((stade1, JSK.capacite, Literal(50766, datatype=XSD.integer)))
    # Correspondance proche DBpedia : ressource Hocine_Aït_Ahmed_Stadium partielle non encore reliée à wd:Q3495484
    g.add((stade1, SKOS.closeMatch, URIRef("http://dbpedia.org/resource/Hocine_Aït_Ahmed_Stadium")))
    g.add((stade1, OWL.sameAs, WD.Q3495484))

    stade2 = new_ind("Stade_2", JSK.Stade, "Stade du 5 Juillet")
    g.add((stade2, JSK.nomStade, Literal("Stade du 5-Juillet-1962", datatype=XSD.string)))
    g.add((stade2, SCHEMA.name, Literal("Stade du 5-Juillet-1962", datatype=XSD.string)))
    g.add((stade2, JSK.ville, Literal("Alger", datatype=XSD.string)))
    g.add((stade2, JSK.capacite, Literal(64200, datatype=XSD.integer)))
    g.add((stade2, OWL.sameAs, DBR.Stade_du_5_Juillet))
    g.add((stade2, OWL.sameAs, WD.Q1535159))

    # --- Compétitions (2) ---
    comp_ch = new_ind("Competition_Championnat", JSK.Competition, "Ligue 1 Mobilis")
    g.add((comp_ch, JSK.nomCompetition, Literal("Ligue 1 Mobilis", datatype=XSD.string)))
    g.add((comp_ch, JSK.typeCompetition, Literal("Championnat", datatype=XSD.string)))
    g.add((comp_ch, OWL.sameAs, DBR.Algerian_Ligue_Professionnelle_1))
    g.add((comp_ch, OWL.sameAs, WD.Q647746))

    comp_cp = new_ind("Competition_Coupe", JSK.Competition, "Coupe d'Algérie")
    g.add((comp_cp, JSK.nomCompetition, Literal("Coupe d'Algérie", datatype=XSD.string)))
    g.add((comp_cp, JSK.typeCompetition, Literal("Coupe nationale", datatype=XSD.string)))
    g.add((comp_cp, OWL.sameAs, DBR.Algerian_Cup))
    g.add((comp_cp, OWL.sameAs, WD.Q2021582))

    # --- Matchs (4, scénario simulé au 10 mars 2026) ---
    m1 = new_ind("Match_1", JSK.MatchChampionnat, "JSK 2-1 MCA (Ligue 1)")
    g.add((m1, JSK.saison, Literal("2025/2026", datatype=XSD.string)))
    g.add((m1, JSK.dateMatch, dt("2025-10-18T19:00:00Z")))
    g.add((m1, JSK.scoreDomicile, Literal(2, datatype=XSD.integer)))
    g.add((m1, JSK.scoreExterieur, Literal(1, datatype=XSD.integer)))
    g.add((m1, JSK.equipeDomicile, eq_jsk))
    g.add((m1, JSK.equipeExterieure, eq_mca))
    g.add((m1, JSK.seJoueDans, stade1))
    g.add((m1, JSK.faitPartieDe, comp_ch))
    for j in (j1, j2, j3, j4):
        g.add((j, JSK.participeAMatch, m1))

    m2 = new_ind("Match_2", JSK.MatchCoupe, "JSK 1-0 MCA (Coupe d'Algérie)")
    g.add((m2, JSK.saison, Literal("2025/2026", datatype=XSD.string)))
    g.add((m2, JSK.dateMatch, dt("2026-02-14T15:00:00Z")))
    g.add((m2, JSK.scoreDomicile, Literal(1, datatype=XSD.integer)))
    g.add((m2, JSK.scoreExterieur, Literal(0, datatype=XSD.integer)))
    g.add((m2, JSK.equipeDomicile, eq_jsk))
    g.add((m2, JSK.equipeExterieure, eq_mca))
    g.add((m2, JSK.seJoueDans, stade2))
    g.add((m2, JSK.faitPartieDe, comp_cp))
    for j in (j1, j2, j3, j4):
        g.add((j, JSK.participeAMatch, m2))

    m3 = new_ind("Match_3", JSK.MatchAmical, "JSK 3-1 MCA (Amical)")
    g.add((m3, JSK.saison, Literal("2025/2026", datatype=XSD.string)))
    g.add((m3, JSK.dateMatch, dt("2025-08-05T17:30:00Z")))
    g.add((m3, JSK.scoreDomicile, Literal(3, datatype=XSD.integer)))
    g.add((m3, JSK.scoreExterieur, Literal(1, datatype=XSD.integer)))
    g.add((m3, JSK.equipeDomicile, eq_jsk))
    g.add((m3, JSK.equipeExterieure, eq_mca))
    g.add((m3, JSK.seJoueDans, stade1))

    m4 = new_ind("Match_4", JSK.MatchChampionnat, "JSK vs MCA (À venir)")
    g.add((m4, JSK.saison, Literal("2025/2026", datatype=XSD.string)))
    g.add((m4, JSK.dateMatch, dt("2026-03-14T20:00:00Z")))
    g.add((m4, JSK.equipeDomicile, eq_jsk))
    g.add((m4, JSK.equipeExterieure, eq_mca))
    g.add((m4, JSK.seJoueDans, stade1))
    g.add((m4, JSK.faitPartieDe, comp_ch))
    # Convocations avant validation médicale/disciplinaire (A. Bada : pré-alerte OWL, dateFinIndispo absente -> DONNEE_INCOMPLETE en CQ5)
    g.add((j1, JSK.estConvoquePour, m4))
    g.add((j3, JSK.estConvoquePour, m4))
    g.add((j4, JSK.estConvoquePour, m4))

    # --- Événements de match (3) ---
    b1 = new_ind("But_1", JSK.But, "But de Redouane Berkane (34e min)")
    g.add((b1, JSK.minuteMatch, Literal(34, datatype=XSD.integer)))
    g.add((b1, JSK.typeBut, Literal("JeuCourant", datatype=XSD.string)))
    g.add((b1, JSK.seProduitDans, m1))
    g.add((b1, JSK.estMarquePar, j3))

    cj1 = new_ind("CartonJaune_1", JSK.Carton, "Carton jaune d'Arthur Bada (52e min)")
    g.add((cj1, JSK.minuteMatch, Literal(52, datatype=XSD.integer)))
    g.add((cj1, JSK.couleurCarton, Literal("Jaune", datatype=XSD.string)))
    g.add((cj1, JSK.seProduitDans, m1))
    g.add((cj1, JSK.estRecuPar, j1))

    cr1 = new_ind("CartonRouge_1", JSK.Carton, "Carton rouge d'Arthur Bada (92e min)")
    g.add((cr1, JSK.minuteMatch, Literal(92, datatype=XSD.integer)))
    g.add((cr1, JSK.couleurCarton, Literal("Rouge", datatype=XSD.string)))
    g.add((cr1, JSK.seProduitDans, m2))
    g.add((cr1, JSK.estRecuPar, j1))

    # --- Indisponibilités (3 : 2 actives + 1 historique clôturée) ---
    bl1 = new_ind("Blessure_1", JSK.Blessure, "Blessure musculaire d'Alexis Guendouz")
    g.add((bl1, JSK.dateDebutIndispo, dt("2026-03-02T00:00:00Z")))
    # Prévision indicative sur 21 jours estimés : explicitement typée "Estimee" (non confirmée)
    g.add((bl1, JSK.dateFinIndispo, dt("2026-03-23T23:59:59Z")))
    g.add((bl1, JSK.statutDateFin, Literal("Estimee", datatype=XSD.string)))
    g.add((bl1, JSK.statutSuivi, Literal("En soins", datatype=XSD.string)))
    g.add((bl1, JSK.estActive, Literal(True, datatype=XSD.boolean)))
    g.add((bl1, JSK.typeBlessure, Literal("Musculaire", datatype=XSD.string)))
    g.add((bl1, JSK.gravite, Literal("Modérée", datatype=XSD.string)))
    g.add((bl1, JSK.affecteJoueur, j2))

    bl_hist = new_ind("Blessure_Historique_1", JSK.Blessure, "Entorse cheville clôturée de Redouane Berkane")
    g.add((bl_hist, JSK.dateDebutIndispo, dt("2026-01-05T00:00:00Z")))
    # Antécédent clôturé de 10 jours : date de fin confirmée, antérieur à Match_2 (14/02) et Match_4 (14/03)
    g.add((bl_hist, JSK.dateFinIndispo, dt("2026-01-15T23:59:59Z")))
    g.add((bl_hist, JSK.statutDateFin, Literal("Confirmee", datatype=XSD.string)))
    g.add((bl_hist, JSK.statutSuivi, Literal("Clôturée", datatype=XSD.string)))
    g.add((bl_hist, JSK.estActive, Literal(False, datatype=XSD.boolean)))
    g.add((bl_hist, JSK.typeBlessure, Literal("Entorse", datatype=XSD.string)))
    g.add((bl_hist, JSK.gravite, Literal("Légère", datatype=XSD.string)))
    g.add((bl_hist, JSK.affecteJoueur, j3))

    sp1 = new_ind("Suspension_1", JSK.Suspension, "Suspension disciplinaire d'Arthur Bada")
    g.add((sp1, JSK.dateDebutIndispo, dt("2026-03-08T00:00:00Z")))
    # dateFinIndispo volontairement omise : suspension exprimée en 2 matchs sans calendrier complet du 2e match
    # (ne pas inventer de date calendaire ni assimiler 2 matchs à 2 jours).
    g.add((sp1, JSK.statutDateFin, Literal("Inconnue", datatype=XSD.string)))
    g.add((sp1, JSK.statutSuivi, Literal("En cours", datatype=XSD.string)))
    g.add((sp1, JSK.estActive, Literal(True, datatype=XSD.boolean)))
    g.add((sp1, JSK.nombreMatchsSuspension, Literal(2, datatype=XSD.integer)))
    g.add((sp1, JSK.affecteJoueur, j1))

    # Hypothèse de noms distincts (UNA explicite sous monde ouvert)
    diff_bn = BNode()
    diff_lst = BNode()
    Collection(g, diff_lst, individuals)
    g.add((diff_bn, RDF.type, OWL.AllDifferent))
    g.add((diff_bn, OWL.distinctMembers, diff_lst))

    return g


def main() -> None:
    """Sérialise jsk_ontology.owl et jsk_ontology.ttl dans ontology/."""
    out_dir = Path(__file__).resolve().parent
    g = build_jsk_graph()

    owl_path = out_dir / "jsk_ontology.owl"
    ttl_path = out_dir / "jsk_ontology.ttl"
    g.serialize(destination=str(owl_path), format="xml")
    g.serialize(destination=str(ttl_path), format="turtle")

    local_classes = [c for c in g.subjects(RDF.type, OWL.Class) if str(c).startswith(BASE_URI)]
    local_ops = [p for p in g.subjects(RDF.type, OWL.ObjectProperty) if str(p).startswith(BASE_URI)]
    local_dps = [p for p in g.subjects(RDF.type, OWL.DatatypeProperty) if str(p).startswith(BASE_URI)]
    local_inds = [i for i in g.subjects(RDF.type, OWL.NamedIndividual) if str(i).startswith(BASE_URI)]
    sameas = list(g.triples((None, OWL.sameAs, None)))
    close_matches = list(g.triples((None, SKOS.closeMatch, None)))

    print(
        f"[OK] Ontologie générée ({len(g)} triplets) -> {owl_path.name} & {ttl_path.name}\n"
        f"     Classes JSK={len(local_classes)} | ObjectProps={len(local_ops)} | "
        f"DatatypeProps={len(local_dps)} | Individus={len(local_inds)} | "
        f"sameAs={len(sameas)} | closeMatch={len(close_matches)}"
    )


if __name__ == "__main__":
    main()
