# Installation en entreprise : Docker Hub et Artifactory

Ce guide installe le pack NSX Federation dans une organisation où tout ce qui s'exécute doit passer par son propre
JFrog Artifactory, et où Artifactory prend les images publiques sur Docker Hub. Le pack et l'image de son
adaptateur sont publiés sur Docker Hub par le workflow de publication du projet. L'organisation les récupère via
Artifactory, les analyse, les copie par leur digest dans un dépôt d'images approuvées, enregistre la somme de
contrôle du pack, et installe depuis ce dépôt. Seul Artifactory a besoin de joindre Docker Hub, et aucune étape n'a
besoin de GitHub : le script qui réécrit le pack sort de l'image du pack avec lui. Seuls les scripts d'installation
facultatifs des étapes 8 et 9 viennent du dépôt sur GitHub. Aucun outil de
signature n'est nécessaire ; un site qui veut aussi vérifier les signatures de la version suit
[Facultatif : vérifier les signatures](#facultatif--vérifier-les-signatures). Une fois les images approuvées, la
personne qui installe peut suivre la version courte, [INSTALL-QUICK.fr.md](INSTALL-QUICK.fr.md), ou la page qui
place les noms du site dans chaque commande, [INSTALL-RUNBOOK.fr.html](INSTALL-RUNBOOK.fr.html) (un seul fichier HTML
à ouvrir dans un navigateur, depuis un clone ou un téléchargement).

Les étapes 2 à 7 ont été testées le 2026-11-26 avec les versions `v1.13.3`, `v1.13.5` et `v1.13.6`, avec JFrog
Container Registry 7.161.26 (l'édition gratuite d'Artifactory) servi en HTTPS avec une autorité interne. Ce mode a
ensuite été exécuté de bout en bout le 2026-11-27 avec la version `v1.13.5` : lecture anonyme sur
`vcfops-approved`, récupération par le proxy cloud, installation depuis Artifactory, compte, et retour arrière vers
`v1.13.3`. La version `v1.13.7` a suivi le même parcours le même jour, sans le retour arrière. Le 2026-11-28, la
version 1.14.0 a été installée par-dessus `v1.13.7` puis ramenée à celle-ci, depuis le registre du lab. La
désinstallation et JFrog Xray restent à tester. [Ce qui a été testé](#ce-qui-a-été-testé) détaille chaque étape.

Pour les autres modes d'installation (téléchargement depuis GitHub, build par vos soins, Harbor), voir
[INSTALL.fr.md](INSTALL.fr.md). English version: [INSTALL-ENTERPRISE.md](INSTALL-ENTERPRISE.md).

## Comment une version parvient à l'organisation

GitHub est la seule source de référence. Personne ne fait de push vers Docker Hub à la main : un tag Git démarre
le workflow de publication, qui construit le pack et l'image de l'adaptateur à partir de ce tag et publie les deux.
Il les signe aussi ; la vérification de ces signatures est facultative
([Facultatif : vérifier les signatures](#facultatif--vérifier-les-signatures)).

![Comment une version arrive dans l'organisation](img/enterprise-path.fr.svg)

Trois éléments sont publiés pour chaque version :

| Élément | Emplacement | Contenu |
| --- | --- | --- |
| Image du pack | `docker.io/sorinplaton/nsxfederation-pak:<release>` | Le fichier `.pak`, `repack.py` (le script de l'étape 7, à partir de la version 1.14.4) et un fichier `SHA256SUMS`, dans une image construite `FROM scratch` : ni système d'exploitation, ni shell. Elle ne peut pas s'exécuter ; elle ne fait que transporter les fichiers |
| Image de l'adaptateur | `docker.io/sorinplaton/nsxfederation@sha256:<digest>` | Le collecteur que le proxy cloud exécute. Le pack la désigne par son digest |
| Version GitHub | `github.com/sorinplaton/vcf-ops-nsx-federation-mp/releases` | Le même `.pak`, sa somme de contrôle, son bundle de signature et un SBOM de l'image de l'adaptateur. Inutile dans ce mode |

Les deux images sont octet pour octet celles de `ghcr.io/sorinplaton/`, avec les mêmes digests.

Le numéro de version publiée et la version du pack sont deux numéros distincts. La version publiée (le tag Git,
`1.14.4`) change à chaque publication ; la version du pack (dans `pack/manifest.txt` et dans le nom de fichier,
`NSXFederation_1.14.3.pak`) ne change que lorsque le contenu du pack change : modèle d'objets, alertes, tableaux de
bord, code de l'adaptateur. La version 1.14.4 a la version de pack 1.14.3 : elle ajoute `repack.py` à l'image du
pack et ne change pas le contenu du pack. Les versions `1.13.1` à `1.13.7` ont
changé la construction, la signature et la documentation : elles livrent donc toutes un pack qui indique 1.13.0. Le
fichier n'est pas le même dans chacune d'elles : `1.13.5` a reconstruit l'image de l'adaptateur avec des dépendances
vérifiées par empreinte, et son pack désigne donc un autre digest d'adaptateur que le pack de `1.13.3`. Identifier
un pack par son SHA-256 et le digest d'adaptateur qu'il désigne, comme dans les notes de version, et non par son nom
de fichier.

Deux images sont nécessaires parce que le `.pak` contient le contenu du pack (modèle d'objets, alertes, tableaux
de bord) et l'adresse de l'image de l'adaptateur, mais pas l'adaptateur lui-même. Dans le pack, `adapter.zip`
contient `NSXFederation.conf` :

```
REGISTRY=ghcr.io
REPOSITORY=/sorinplaton/nsxfederation
DIGEST=sha256:...
```

Au démarrage du compte, le proxy cloud lance un `docker pull` de `REGISTRY` + `REPOSITORY` + `@DIGEST`. L'étape 7
réécrit les deux premières lignes pour que la récupération se fasse depuis Artifactory. Le digest ne change pas :
le proxy cloud exécute donc toujours exactement l'image qui a été promue et analysée.

Chaque étape ci-dessous copie et vérifie les images par leur digest. Un tag comme `1.13.3` est une étiquette qui
peut être déplacée vers une autre image ; un digest est le SHA-256 de l'image elle-même et ne peut pas l'être.

## Qui fait quoi

| Rôle | Machine | Étapes |
| --- | --- | --- |
| Administrateur Artifactory | Interface d'Artifactory | 1, une seule fois |
| Ingénieur plateforme ou sécurité | Hôte de promotion : une machine Linux qui joint Artifactory, avec `python3`, `unzip` et soit `skopeo`, soit Docker ([étape 2](#2-préparer-lhôte-de-promotion)) | 2 à 7, à chaque version |
| Administrateur VMware | Hôte de promotion ou n'importe quelle machine dont le navigateur joint VCF Operations | 8 et 9 |

Une seule personne peut tenir les trois rôles. La séparation aide là où des approbations sont exigées : une image
devient utilisable en production à l'étape 6, quand elle est copiée dans `vcfops-approved`.

## Demandes à envoyer avant la première installation

Chaque équipe reçoit sa propre liste. Copier les listes telles quelles dans les tickets ; les valeurs entre
chevrons sont celles que choisit l'organisation.

**Administrateurs Artifactory**

- Un dépôt distant Docker de Docker Hub (`https://registry-1.docker.io/`, authentification par jeton activée), ou
  la clé du dépôt existant. Un compte Docker Hub sur ce dépôt si le site récupère beaucoup d'images sur Docker Hub.
- Un dépôt Docker local `vcfops-approved`, API Docker V2.
- L'accès anonyme activé, et une permission : utilisateur `anonymous`, Read, sur `vcfops-approved` seulement.
- Un compte de service `<svc-vcfops-promote>` avec Read sur le dépôt distant et Read, Annotate et Deploy sur
  `vcfops-approved`, et un jeton d'identité pour ce compte.
- Facultatif : un dépôt local générique pour les packs réécrits, par exemple `vcfops-generic-local`, avec Deploy
  pour le même compte et Read pour les administrateurs VMware.
- La méthode d'accès Docker de l'instance (Repository Path ou Subdomain) et le certificat de l'autorité qui a émis
  son certificat HTTPS, si cette autorité est interne.

**Réseau et pare-feu**

- Les lignes de [Accès réseau](#accès-réseau) ci-dessous. Sur un site sans accès à Internet, voir plutôt
  [Sites sans accès à Internet](#sites-sans-accès-à-internet).

**Ingénierie plateforme ou sécurité**

- Un hôte de promotion (Linux) et les outils de l'étape 2, ou l'autorisation de les exécuter en conteneurs.
- La politique d'analyse des deux images (par exemple Xray sur `vcfops-approved`) et la personne qui valide le
  résultat.
- Un emplacement où enregistrer, pour chaque version, les deux digests d'images (étape 3) et le SHA-256 du pack
  réécrit (étape 7).

**Administrateurs VMware**

- Le mot de passe admin de VCF Operations, pour l'installation et l'option des packs non signés.
- Root sur chaque proxy cloud qui exécutera le compte, pour l'étape 8 : une fenêtre SSH, ou les opérations
  d'invité de vCenter.
- Un compte NSX en lecture seule sur chaque Global Manager et Local Manager ; le compte intégré `audit` convient.

**Comité des changements**

- L'approbation pour activer « Allow unsigned PAK installation » le temps de l'installation. La justification se
  trouve dans la section suivante.

## L'option des packs non signés : justification pour le comité des changements

VCF Operations n'installe un pack sans cette option que s'il est signé par Broadcom (KB 415279). Pour tout autre
pack, un administrateur active « Allow unsigned PAK installation » dans la console d'administration, installe, puis
désactive l'option.

Les scripts changent cette option par CaSA. CaSA (Cluster and Slice Administration) est l'API d'administration des
nœuds de VCF Operations, à l'adresse `https://<VCF Operations>/casa`. La console d'administration
(`https://<VCF Operations>/admin`) s'appuie sur elle : état du cluster, mises à niveau, installation des packs, et
réglages comme « Allow unsigned PAK installation ». Elle accepte le compte local `admin` en authentification
basique, et chaque appliance la documente à `https://<VCF Operations>/casa/api-guide.html`. L'API suite (`/suite-api`) est l'autre API de VCF Operations, celle
des objets, des adaptateurs et des alertes.

- **Pourquoi il n'y a pas de signature Broadcom.** Il s'agit d'un pack communautaire sous licence MIT, publié sur
  GitHub. Ce n'est pas un produit Broadcom : Broadcom ne le signe pas, et aucun tiers ne peut obtenir cette
  signature.
- **Combien de temps l'option reste activée.** Le temps du téléversement et de l'installation seulement.
  `install/install_unsigned.sh` l'active par l'API CaSA de VCF Operations juste avant le téléversement, et la
  désactive quelle que soit l'issue de l'installation (succès, échec, Ctrl-C), en relisant l'état à chaque fois ; il
  se termine avec un code différent de 0 si l'option pourrait être encore activée. Le téléversement est fait par
  l'administrateur dans l'interface : l'API de téléversement de CaSA refuse un pack non signé même avec l'option
  activée (VCF Operations 9.1.2). L'option s'applique à toute l'instance : l'administrateur vérifie donc à la fin que
  la console d'administration l'affiche désactivée.
- **Ce qui remplace la signature Broadcom.** Trois contrôles, tous tenus par l'organisation :
  1. Étape 6 : les deux images sont copiées par leur digest dans `vcfops-approved`, et seul le compte de promotion
     peut y écrire. Le pack désigne l'image de l'adaptateur par son digest : le proxy cloud ne peut donc exécuter
     que l'image qui a été promue et analysée.
  2. Étape 7 : l'organisation enregistre le SHA-256 du pack `_site` réécrit. L'étape 9 le donne au script
     d'installation (`FEDMP_PAK_SHA256`), qui refuse tout autre fichier avant tout téléversement.
  3. Étape 9 : l'option des packs non signés n'est activée que le temps de l'installation, comme décrit ci-dessus.

  Un contrôle supplémentaire facultatif vérifie les signatures que le workflow de publication pose sur les images :
  [Facultatif : vérifier les signatures](#facultatif--vérifier-les-signatures).
- **Ce que change la réécriture.** `repack.py` change deux lignes du pack, `REGISTRY` et `REPOSITORY`, pour que le
  proxy cloud récupère l'image depuis Artifactory. La ligne `DIGEST`, qui décide de ce qui s'exécute, reste telle
  qu'elle a été publiée. L'étape 7 affiche les trois lignes pour en garder la trace.
- **Risque résiduel.** Tant que l'option est activée, un administrateur pourrait installer n'importe quel pack non
  signé. Garder la fenêtre courte, et faire les vérifications avant d'activer l'option (l'étape 9 montre l'ordre).

## Accès réseau

![Installation en entreprise : flux réseau](img/enterprise-network.fr.svg)

| Depuis | Vers | Port | Usage |
| --- | --- | --- | --- |
| Artifactory | `registry-1.docker.io`, `auth.docker.io`, `production.cloudflare.docker.com` | TCP 443 | Le dépôt distant Docker Hub. La plupart des instances Artifactory l'ont déjà |
| Hôte de promotion | Artifactory | TCP 443 | Récupération depuis le dépôt distant, push vers `vcfops-approved` |
| Hôte de promotion ou poste d'administration | `github.com` | TCP 443 | Seulement pour les scripts d'installation des étapes 8 et 9 (`install/`, depuis un clone du dépôt). Une installation par l'interface n'a besoin de rien sur GitHub : l'image du pack contient `repack.py`. Seule une version antérieure à 1.14.4 a besoin de `raw.githubusercontent.com`, une seule fois, pour télécharger `repack.py` (étape 2) |
| Hôte de promotion | `quay.io` et les hôtes vers lesquels il renvoie le téléchargement des couches | TCP 443 | Seulement avec la variante Docker de l'étape 2, qui exécute skopeo à partir de son image. L'image peut aussi passer par un dépôt distant d'Artifactory |
| Hôte de promotion ou poste d'administration | VCF Operations | TCP 443 | Installation du pack et création du compte (étape 9) |
| Chaque proxy cloud du groupe de collecteurs | Artifactory | TCP 443 | Récupération de l'image de l'adaptateur depuis `vcfops-approved`, sans authentification |
| Hôte de promotion ou poste d'administration | Chaque proxy cloud du groupe de collecteurs | TCP 22 | Seulement avec `install/cluster_ca.py` (étape 8), le temps de l'exécution |
| Proxy cloud | Global Managers et Local Managers | TCP 443 | Collecte |

Dans ce mode, le proxy cloud n'a besoin d'aucun accès à Internet. La collecte reste entre le proxy cloud, les
managers NSX et VCF Operations. La vérification facultative des signatures demande d'autres lignes, listées dans
[Facultatif : vérifier les signatures](#accès-réseau-pour-la-vérification-des-signatures).

## Liste de contrôle

- [ ] 1. Artifactory : dépôt distant Docker Hub, `vcfops-approved`, lecture anonyme sur ce dépôt, compte de promotion
- [ ] 2. Hôte de promotion : outils, paramètres
- [ ] 3. Image du pack récupérée via Artifactory, pack extrait, somme de contrôle OK, les deux digests enregistrés
- [ ] 4. Facultatif : signatures de l'image du pack et de l'image de l'adaptateur vérifiées
- [ ] 5. Les deux images analysées, si l'organisation l'exige
- [ ] 6. Les deux images copiées par leur digest dans `vcfops-approved`
- [ ] 7. Pack pointant vers `vcfops-approved`, mis à disposition des personnes qui installent
- [ ] 8. Chaque proxy cloud du groupe de collecteurs fait confiance à Artifactory et récupère l'image de l'adaptateur sans authentification
- [ ] 9. Pack installé et compte créé ([INSTALL.fr.md](INSTALL.fr.md), étapes 6 à 10)

## 1. Préparer Artifactory (une seule fois)

*À exécuter dans : l'interface d'Artifactory, en tant qu'administrateur.* Les noms de menu sont ceux de
l'interface JFrog Platform 7.x.

1. **Dépôt distant Docker Hub.** La plupart des sites en ont déjà un, souvent appelé `docker-remote` ou
   `dockerhub-remote` ; le réutiliser. Pour en créer un : Administration, Repositories, Create a Repository,
   Remote, Docker. URL `https://registry-1.docker.io/`, « Enable Token Authentication » activé. Ajouter un
   utilisateur et un jeton Docker Hub dans les paramètres du dépôt si le site récupère beaucoup d'images sur Docker
   Hub : les récupérations anonymes sont limitées par adresse IP, et le cache d'Artifactory n'aide qu'après la
   première récupération.
2. **Dépôt des images approuvées.** Create a Repository, Local, Docker, clé `vcfops-approved`, version de l'API
   Docker V2. Seules les images promues y vont.
3. **Lecture anonyme sur ce seul dépôt.** Le proxy cloud récupère l'image sans identifiant : VCF Operations n'a
   aucun réglage pour l'authentification auprès d'un registre. Administration, User Management, Settings :
   « Allow Anonymous Access » activé. Puis Permissions, New Permission : ressource `vcfops-approved` seulement,
   utilisateur `anonymous`, action Read. Le dépôt distant et tous les autres dépôts restent fermés aux
   utilisateurs anonymes. Un site qui n'autorise aucun accès anonyme peut sauter ce point et suivre
   [Sans lecture anonyme](#sans-lecture-anonyme) à l'étape 8.
4. **Compte de promotion.** Un utilisateur ou un compte de service avec Read sur le dépôt distant Docker Hub, et
   Read, Annotate et Deploy sur `vcfops-approved`. Lui créer un jeton d'identité (Edit Profile, Generate an
   Identity Token) : les commandes ci-dessous utilisent ce jeton comme mot de passe.

L'adresse d'une image dépend de la méthode d'accès Docker de l'instance Artifactory. Avec la méthode par défaut,
Repository Path, une image est `<artifactory>/<repository key>/<image>`. Avec la méthode Subdomain, elle est
`<repository key>.<artifactory>/<image>` : adapter les variables de l'étape 2 en conséquence.

## 2. Préparer l'hôte de promotion

*À exécuter sur : l'hôte de promotion.* Installer les outils depuis les paquets de la distribution :

```bash
# Ubuntu ou Debian
sudo apt-get install -y skopeo python3 unzip curl

# RHEL, Rocky Linux ou AlmaLinux
sudo dnf install -y skopeo python3 unzip curl
```

`repack.py`, le script de l'étape 7, n'a pas à être téléchargé : il sort de l'image du pack en même temps que le
pack (étape 3). L'image du pack le contient à partir de la version 1.14.4. Pour une version antérieure, le
télécharger une fois depuis le tag de cette version et lancer `python3 repack.py` à l'étape 7 :

```bash
curl -LO https://raw.githubusercontent.com/sorinplaton/vcf-ops-nsx-federation-mp/v<version>/tools/repack.py
```

**Docker au lieu de skopeo.** Beaucoup de sites autorisent Docker sur un hôte mais pas de paquets supplémentaires.
skopeo s'exécute alors en conteneur, et rien d'autre n'est installé. Définir la fonction ci-dessous dans le shell et
garder toutes les commandes des étapes 3 à 7 telles quelles ; c'est ainsi que le runbook du lab les a exécutées.
`certs/ca.crt` est l'autorité interne d'Artifactory :

```bash
mkdir -p certs && cp internal-ca.crt certs/ca.crt
skopeo() { docker run --rm --network host -u "$(id -u)" -v "$PWD:/w" -w /w -v "$PWD/certs:/certs:ro" \
             quay.io/skopeo/stable:v1.25.1 "$@"; }
```

Dans le conteneur, skopeo ne voit pas `/etc/containers/certs.d` : ajouter `--cert-dir /certs` à `skopeo inspect`,
et `--src-cert-dir /certs --dest-cert-dir /certs` à `skopeo copy`.

L'étape 6 peut aussi utiliser Docker lui-même : voir [Docker seul](#docker-seul).

Si Artifactory utilise un certificat émis par une autorité interne, donner cette autorité à skopeo. skopeo lit un
dossier qui porte le nom du registre :

```bash
sudo mkdir -p /etc/containers/certs.d/artifactory.example.com
sudo cp internal-ca.crt /etc/containers/certs.d/artifactory.example.com/ca.crt
```

Les commandes ci-dessous utilisent ces paramètres. Les définir dans chaque nouveau shell ; le jeton est saisi, pas
enregistré :

```bash
ART=artifactory.example.com          # nom d'hôte d'Artifactory, avec :port s'il n'écoute pas sur 443
HUB=dockerhub-remote                 # clé du dépôt distant Docker Hub
APPROVED=vcfops-approved             # clé du dépôt local de l'étape 1
RELEASE=1.14.4                       # version à installer : le tag de la version GitHub sans le v
ART_USER=svc-vcfops-promote
read -rs ART_TOKEN                   # jeton d'identité du compte de promotion
```

Les versions à partir de 1.13.7 sont construites sur une base Wolfi (étape 5). Un site qui ne l'accepte pas
définit `RELEASE=1.13.6`, la dernière version sur la base Debian 12 : version de pack 1.13.0
(`NSXFederation_1.13.0.pak`), sans les changements de 1.14 (CHANGELOG.md). Les commandes de ce guide lisent la
version du pack dans le pack, donc rien d'autre ne change. Les deux
bases, Debian 12 et Wolfi, ont été testées de bout en bout dans le lab.

## 3. Récupérer le pack via Artifactory

*À exécuter sur : l'hôte de promotion.* La première commande résout le tag en digest ; toutes les commandes
suivantes utilisent le digest, et un tag déplacé entre-temps ne change donc rien. La seconde copie l'image du pack
depuis Artifactory vers un dossier local au format OCI, et les lignes Python extraient son unique couche :

```bash
PAK_DIGEST=$(skopeo inspect --creds "$ART_USER:$ART_TOKEN" --format '{{.Digest}}' \
  docker://$ART/$HUB/sorinplaton/nsxfederation-pak:$RELEASE)
echo "$PAK_DIGEST"

rm -rf pakimg && skopeo copy --all --src-creds "$ART_USER:$ART_TOKEN" \
  docker://$ART/$HUB/sorinplaton/nsxfederation-pak@$PAK_DIGEST oci:pakimg:pak
python3 - <<'EOF'
import json, tarfile
blob = lambda d: json.load(open("pakimg/blobs/sha256/" + d.split(":")[1]))
man = blob(json.load(open("pakimg/index.json"))["manifests"][0]["digest"])
while "manifests" in man:                      # une liste d'images : prendre l'image qu'elle contient
    man = blob(man["manifests"][0]["digest"])
tarfile.open("pakimg/blobs/sha256/" + man["layers"][0]["digest"].split(":")[1]).extractall(".")
EOF
ls pak/ && (cd pak && sha256sum -c SHA256SUMS)
```

Résultat attendu : `pak/NSXFederation_<version>.pak`, `pak/repack.py` et `pak/SHA256SUMS`, puis
`NSXFederation_<version>.pak: OK` et `repack.py: OK`. La version du pack peut différer du numéro de la version
publiée : une version qui ne change pas le contenu du pack garde la version de pack de la précédente (la version
1.14.4 livre `NSXFederation_1.14.3.pak`).

Sur une machine avec Docker qui fait confiance à Artifactory, le même fichier s'obtient avec `docker pull`,
`docker create --name pak <image>`, `docker cp pak:/pak/. ./` et `docker rm pak`.

Lire ensuite le digest de l'image de l'adaptateur que désigne le pack. Les étapes 6 à 8 l'utilisent :

```bash
unzip -p pak/NSXFederation_*.pak adapter.zip > /tmp/adapter.zip
AD_DIGEST=$(unzip -p /tmp/adapter.zip '*.conf' | sed -n 's/^DIGEST=//p'); echo "$AD_DIGEST"
```

Enregistrer `PAK_DIGEST` et `AD_DIGEST`. Les notes de version sur GitHub donnent le SHA-256 du pack et le digest
d'adaptateur qu'il désigne : les comparer avec ce que l'étape 3 a affiché.

## 4. Facultatif : vérifier les signatures

Facultatif, et inutile pour les étapes suivantes. Pour ajouter cette vérification, voir
[Facultatif : vérifier les signatures](#facultatif--vérifier-les-signatures).

## 5. Analyser

*À exécuter sur : Artifactory ou l'outil d'analyse de l'organisation.* Analyser les deux images là où
l'organisation analyse ses images, par exemple avec JFrog Xray sur le dépôt distant ou sur `vcfops-approved`.
Résultats attendus :

- L'image du pack contient deux fichiers et aucun système d'exploitation. Un outil d'analyse n'y trouve aucun
  paquet.
- L'image de l'adaptateur est une base Wolfi avec Python 3.11 et les paquets du SDK (Debian 12 jusqu'à la version
  1.13.6). Son SBOM figure en fichier dans la version GitHub (`NSXFederation_<version>.sbom.cdx.json`), et
  accompagne aussi l'image sous forme d'attestation signée
  ([Facultatif : vérifier les signatures](#vérifier-les-images-après-létape-3)). La version contient aussi le rapport Trivy du projet
  (`NSXFederation_<version>.trivy.txt`) : la construction de la version s'arrête sur une vulnérabilité HIGH ou
  CRITICAL qui a un correctif (CRITICAL seulement jusqu'à la version 1.13.7). L'analyse du build 1.13.7 n'a trouvé aucune vulnérabilité ; les versions jusqu'à 1.13.6 portent
  une centaine de vulnérabilités HIGH ou CRITICAL de la base Debian sans version corrigée, comme l'explique
  [SECURITY.md](../SECURITY.md).

## 6. Promouvoir : copier dans le dépôt des images approuvées

*À exécuter sur : l'hôte de promotion.* Copier les deux images par leur digest. `--all` copie l'image exactement
telle qu'elle a été publiée. Les deux images sont aujourd'hui des manifestes simples, mais dans le lab l'image du
pack est sortie avec un autre digest quand elle a été copiée sans `--all`. Avec un autre digest, ce qui se trouve
dans `vcfops-approved` n'est plus l'image que désigne le pack et qui a été analysée. `--preserve-digests` fait
s'arrêter skopeo plutôt que de changer un digest :

```bash
C="--all --preserve-digests --src-creds $ART_USER:$ART_TOKEN --dest-creds $ART_USER:$ART_TOKEN"
skopeo copy $C docker://$ART/$HUB/sorinplaton/nsxfederation@$AD_DIGEST       docker://$ART/$APPROVED/nsxfederation:$RELEASE
skopeo copy $C docker://$ART/$HUB/sorinplaton/nsxfederation-pak@$PAK_DIGEST  docker://$ART/$APPROVED/nsxfederation-pak:$RELEASE

for i in nsxfederation nsxfederation-pak; do
  skopeo inspect --creds "$ART_USER:$ART_TOKEN" --format "$i {{.Digest}}" docker://$ART/$APPROVED/$i:$RELEASE
done
```

Résultat attendu : les deux digests de l'étape 3. Seul le compte de promotion peut écrire dans `vcfops-approved`
(étape 1) : une image qui s'y trouve avec le digest enregistré est donc celle qui a été promue. Pour vérifier plus
tard les signatures depuis `vcfops-approved`, les copier aussi : voir
[Facultatif : vérifier les signatures](#copier-les-signatures-étape-6).

Avec Artifactory Pro, l'API de promotion Docker ou `jf rt docker-promote` peut faire cette copie à l'intérieur
d'Artifactory. Cette voie n'a pas été testée ; vérifier ensuite les digests de la même façon.

### Docker seul

Les deux images sont des manifestes simples, pas des listes : `docker pull`, `docker tag` et `docker push` peuvent
donc les promouvoir. Le digest ne se conserve que si Docker garde les couches exactement telles qu'il les a reçues,
ce que fait le magasin d'images containerd : `docker info` affiche alors
`driver-type io.containerd.snapshotter.v1`. Avec l'ancien magasin (`overlay2` seul), Docker peut recompresser les
couches et faire le push d'une image avec un autre digest. Vérifier le digest après le push, à chaque fois :

```bash
docker login $ART -u "$ART_USER" --password-stdin <<< "$ART_TOKEN"
for i in "nsxfederation@$AD_DIGEST" "nsxfederation-pak@$PAK_DIGEST"; do
  docker pull $ART/$HUB/sorinplaton/$i
  docker tag  $ART/$HUB/sorinplaton/$i $ART/$APPROVED/${i%@*}:$RELEASE
  docker push $ART/$APPROVED/${i%@*}:$RELEASE | tail -1      # la ligne "digest: sha256:..." doit afficher le digest de l'étape 3
done
docker logout $ART
```

Si un digest diffère, supprimer ce tag de `vcfops-approved` et copier avec skopeo, installé ou en conteneur.

## 7. Faire pointer le pack vers le dépôt des images approuvées

*À exécuter sur : l'hôte de promotion.* `repack.py`, sorti de l'image du pack à l'étape 3, réécrit les lignes
`REGISTRY` et `REPOSITORY` à l'intérieur du
pack, dans le fichier même, et affiche le fichier `.conf` réécrit. Travailler sur une copie, pour que l'original
reste tel qu'il a été publié :

```bash
V=$(ls pak/NSXFederation_*.pak | sed 's/.*NSXFederation_\(.*\)\.pak/\1/')
cp pak/NSXFederation_$V.pak NSXFederation_${V}_site.pak
python3 pak/repack.py NSXFederation_${V}_site.pak $ART $APPROVED/nsxfederation | grep -E '^(REGISTRY|REPOSITORY|DIGEST)='
```

Résultat attendu :

```
REGISTRY=artifactory.example.com
REPOSITORY=/vcfops-approved/nsxfederation
DIGEST=sha256:...          # le même que AD_DIGEST
```

Le pack réécrit est celui que l'organisation installe. Sa somme de contrôle ne correspond plus à celle publiée,
parce que deux lignes ont changé ; la ligne du digest, qui décide de ce qui s'exécute, n'a pas changé. Enregistrer
son SHA-256 avec les deux digests de l'étape 3 : la personne qui installe le vérifie à l'étape 9.

```bash
sha256sum NSXFederation_${V}_site.pak | tee NSXFederation_${V}_site.pak.sha256
```

Ranger le pack là où les personnes qui installent prennent les fichiers approuvés, par exemple dans un dépôt
générique :

```bash
curl -fS -u "$ART_USER:$ART_TOKEN" -T NSXFederation_${V}_site.pak \
  -H "X-Checksum-Sha256: $(sha256sum NSXFederation_${V}_site.pak | cut -d' ' -f1)" \
  "https://$ART/artifactory/vcfops-generic-local/nsx-federation/$RELEASE/NSXFederation_${V}_site.pak"
```

## 8. Proxys cloud : faire confiance à Artifactory et tester la récupération

*À exécuter sur : chaque proxy cloud du groupe de collecteurs qui exécute le compte, en tant que root.* VCF
Operations peut démarrer l'adaptateur sur n'importe quel membre du groupe, puis sur un autre quand un membre tombe :
chaque membre a donc besoin de ce que cette étape met en place. Avec un seul proxy cloud, le groupe se réduit à
lui. [Groupes de collecteurs](#groupes-de-collecteurs) ci-dessous traite tout le groupe en une exécution. SSH est
désactivé par défaut sur un proxy cloud. L'activer le temps de l'étape, ou exécuter les commandes par les
opérations d'invité de vCenter, comme dans
[INSTALL.fr.md, étape 4](INSTALL.fr.md#4-le-proxy-cloud-fait-confiance-au-certificat-du-registre).

Si Artifactory utilise une autorité interne, Docker sur le proxy cloud a besoin du certificat de cette autorité,
dans un dossier qui porte exactement le nom de la valeur `REGISTRY` de l'étape 7, avec `:port` s'il y en a un.
Docker lit ce dossier à chaque récupération ; il n'a pas besoin de redémarrer :

```bash
mkdir -p /etc/docker/certs.d/artifactory.example.com
cp internal-ca.crt /etc/docker/certs.d/artifactory.example.com/ca.crt
```

Récupérer ensuite l'image de l'adaptateur comme le fera VCF Operations, sans authentification :

```bash
docker logout artifactory.example.com 2>/dev/null
docker pull artifactory.example.com/vcfops-approved/nsxfederation@sha256:...   # AD_DIGEST
```

| Résultat | Signification |
| --- | --- |
| `Status: Downloaded newer image` ou `Image is up to date` | Prêt. L'image reste aussi en cache sur le proxy cloud |
| `unauthorized` ou `authentication required` | La lecture anonyme manque sur `vcfops-approved` (étape 1, point 3) |
| `x509: certificate signed by unknown authority` | L'autorité manque, ou le nom de son dossier ne correspond pas à `REGISTRY` |
| `manifest unknown` | L'image n'est pas dans `vcfops-approved` sous ce digest : l'étape 6 a été sautée, ou la copie a changé le digest (faite sans `--all`) |

Une mise à niveau ou un redéploiement du proxy cloud supprime le dossier du certificat ; le vérifier après l'un
ou l'autre (voir [Quand le groupe change](#quand-le-groupe-change)).

**Le champ Custom CA du proxy cloud ne suffit pas.** L'OVA du proxy cloud a un champ pour un certificat d'autorité
personnalisé (KB 320340). Le lab l'a testé en décembre 2026 sur le second proxy cloud d'un groupe de collecteurs,
avec l'autorité du registre du lab dans ce champ : le certificat est arrivé dans les magasins de confiance Java du
proxy cloud, ni dans le magasin de certificats du système, ni dans Docker. `curl` échouait sur le registre, et
`docker pull` répondait toujours `x509: certificate signed by unknown authority`, même après un redémarrage de
Docker. Seul le dossier `certs.d` ci-dessus a permis la récupération. Remplir ce champ si l'organisation le veut
pour d'autres raisons ; il ne remplace pas cette étape.

### Groupes de collecteurs

`install/cluster_ca.py` fait l'étape 8 sur chaque membre d'un groupe de collecteurs, depuis l'hôte de promotion ou
un poste d'administration, par SSH : il écrit le fichier de l'autorité là où il manque, n'y touche pas là où il
est déjà identique, et récupère l'image de l'adaptateur par son digest sur chaque membre, sans authentification,
comme le fait VCF Operations. Un identifiant enregistré sur un proxy cloud n'est ni utilisé ni supprimé. Les
membres viennent de VCF Operations (`--group`, un utilisateur en lecture seule suffit) ou d'un fichier (`--hosts`,
un hôte par ligne) ; l'image et le dossier du registre viennent du pack `_site` de l'étape 7. Il faut Python 3 et
la commande `ssh` ; SSH doit être activé sur les proxys cloud pendant l'exécution.

```bash
export OPS_HOST=ops.example.com; read -rs OPS_PW; export OPS_PW     # seulement pour --group
python3 install/cluster_ca.py --pak NSXFederation_${V}_site.pak --group <groupe de collecteurs> --list
python3 install/cluster_ca.py --pak NSXFederation_${V}_site.pak --group <groupe de collecteurs> --ca internal-ca.crt
```

Résultat attendu : un `OK` par membre, puis `All <n> cloud proxies trust the registry and pull the image without a
login`. Le code de sortie vaut 1 quand un membre n'est pas prêt ; la ligne de ce membre dit pourquoi (SSH, fichier
de l'autorité, ou la récupération, avec la signification du tableau ci-dessus). Un membre qui a déjà un autre
`ca.crt` pour ce registre est signalé et laissé tel quel ; `--replace` le remplace et garde l'ancien fichier sous
`ca.crt.bak-<date>`. `--check` n'écrit rien : il compare le fichier de l'autorité et teste la récupération, pour
un contrôle périodique ou après un changement du groupe.

`--group` lit `/api/collectorgroups` et `/api/collectors` de la Suite API. Le script a été testé contre de faux
proxys cloud et une fausse Suite API (`tests/test_cluster_ca.py`) ; l'exécution sur les deux proxys cloud du
groupe du lab reste à faire. D'ici là, `--hosts` avec un fichier des membres est l'entrée la plus sûre.

#### Quand le groupe change

| Événement | Que faire |
| --- | --- |
| Un proxy cloud rejoint le groupe | Relancer `cluster_ca.py` avant que le compte puisse s'exécuter dessus. Il ne traite que le nouveau membre ; les autres affichent `already in place` |
| Un proxy cloud est mis à niveau ou redéployé | Le dossier `certs.d` et l'image en cache ont disparu. Relancer `cluster_ca.py`, ou avec `--check` pour voir lesquels |
| Une nouvelle version est installée | Lancer `cluster_ca.py --check` avec le nouveau pack `_site` : l'autorité reste, la récupération du nouveau digest est testée sur chaque membre |
| L'autorité d'Artifactory change | Lancer avec la nouvelle autorité et `--replace`, avant que le certificat d'Artifactory change |

Un membre sans l'autorité fonctionne jusqu'à ce que le compte passe sur lui. Le compte échoue alors avec `Failed to
download image` dans `collector.log` de ce membre, sauf si l'image y est déjà en cache. Le passage du compte d'un
membre à un autre, quand un membre tombe, n'a pas encore été testé dans le lab.

#### Sans rien sur les proxys cloud

Quand Artifactory présente un certificat d'une autorité publique, que le proxy cloud reconnaît déjà, rien de
l'étape 8 n'est nécessaire sur aucun membre, ni maintenant, ni après une mise à niveau, un redéploiement ou
l'arrivée d'un membre. Sur beaucoup d'instances Artifactory, un répartiteur de charge ou un proxy inverse placé
devant porte ce certificat : un second nom d'hôte avec un certificat public, pour le seul point d'accès Docker,
suffit. `REGISTRY` de l'étape 7 est alors ce nom d'hôte. Le test de récupération de l'étape 8 reste valable. Cette
voie n'a pas été testée dans le lab, qui n'a pas de certificat public.

### Sans lecture anonyme

L'adaptateur démarre à partir d'une image déjà présente sur le proxy cloud, même quand le registre refuse la
récupération. Sur un site qui interdit l'accès anonyme, un administrateur récupère l'image une fois avec un
identifiant, en root sur chaque proxy cloud qui exécute le compte, puis se déconnecte. Aucun identifiant ne reste
sur le proxy cloud :

```bash
docker login artifactory.example.com -u <compte avec Read sur vcfops-approved>
docker pull artifactory.example.com/vcfops-approved/nsxfederation@sha256:...   # AD_DIGEST
docker logout artifactory.example.com
```

Refaire cette récupération pour chaque nouvelle version, avant l'installation de l'étape 9, et après tout ce qui
vide le magasin d'images du proxy cloud (un redéploiement, une mise à niveau, un `docker image prune`). Sans
l'image, le compte échoue avec `Failed to download image` dans `collector.log`. Un identifiant enregistré pour
l'utilisateur du collecteur, pour que le proxy cloud récupère l'image lui-même, n'a pas été testé.

## 9. Installer

Installer `NSXFederation_<version>_site.pak` avec [INSTALL.fr.md](INSTALL.fr.md), étapes 6 à 10 : option des packs
non signés, installation, compte, vérification de la collecte, groupe et alertes facultatifs. Sans cette option,
VCF Operations n'accepte que les packs signés par Broadcom (KB 415279).

Le script d'installation vérifie d'abord le pack (`install/verify_pak.sh`). Il n'a besoin d'aucun outil
supplémentaire ni d'aucun réseau. Lui donner le SHA-256 enregistré à l'étape 7 : il refuse alors tout autre fichier
avant que l'option soit activée. Il affiche aussi l'image de l'adaptateur que désigne le pack ; le digest doit être
le `AD_DIGEST` de l'étape 3. Lancer d'abord la vérification seule, avant d'activer l'option :

```bash
export FEDMP_PAK_SHA256=<the SHA-256 of step 7>
install/verify_pak.sh NSXFederation_${V}_site.pak      # « pack checksum: matches the recorded value », puis l'image de l'adaptateur
install/install_unsigned.sh NSXFederation_${V}_site.pak   # vérifie, active, téléversement dans l'interface, désactive, redémarre
```

Sans `FEDMP_PAK_SHA256`, le script vérifie `NSXFederation_${V}_site.pak.sha256` de l'étape 7 quand il se trouve à
côté du pack. Sans l'un ni l'autre, il refuse le pack ; `FEDMP_ALLOW_UNCHECKED=1` l'installe quand même, avec un avertissement.
Enregistrer la somme de contrôle à l'étape 7 et la donner ici est le contrôle recommandé : un fichier `.sha256`
voyage avec le pack et prouve moins qu'une valeur gardée avec le changement. Pour vérifier aussi les signatures à ce moment, voir
[Facultatif : vérifier les signatures](#vérification-à-linstallation-étape-9).

## Mise à niveau vers une nouvelle version

Refaire les étapes 3 à 9 avec la nouvelle valeur de `RELEASE`. Rien ne change dans Artifactory : le dépôt distant
récupère le nouveau tag sur Docker Hub la première fois qu'il lui est demandé. Garder les images précédentes dans
`vcfops-approved` jusqu'à ce que la nouvelle version tourne, pour pouvoir réinstaller le pack précédent.

## Revenir à la version précédente

Un retour arrière réinstalle le pack précédent par-dessus le pack actuel. Il a été testé le 2026-11-27 de `v1.13.5`
vers `v1.13.3`, deux versions avec la même version de pack, puis le 2026-11-28 vers une version de pack inférieure,
de 1.14.0 (sous la forme de la bêta de lab `1.14.0-beta.1`) vers `v1.13.7` (pack 1.13.0), depuis le registre du lab.
Il a besoin de trois éléments de la version précédente : ses images encore présentes dans
`vcfops-approved` (raison pour laquelle [Mise à niveau](#mise-à-niveau-vers-une-nouvelle-version) demande de les
garder), son pack `_site`, et le SHA-256 enregistré de ce pack.

1. Vérifier que l'image précédente de l'adaptateur est toujours là, par le digest que son pack désigne :
   `skopeo inspect docker://$ART/$APPROVED/nsxfederation@<previous AD_DIGEST>`.
2. Installer le pack `_site` précédent comme à l'étape 9, avec son propre `FEDMP_PAK_SHA256`. Au téléversement
   dans l'interface, cocher « Install the PAK file even if it is already installed », l'option qui permet à VCF
   Operations d'installer un pack qui n'est pas plus récent que le pack installé. Une même version de pack et une
   version inférieure ont été testées ainsi. VCF Operations indique la version précédente quelques minutes avant la
   fin de l'installation ; `install_unsigned.sh` attend cette fin (HTTP 412) avant de désactiver le réglage.
3. `install_unsigned.sh` supprime ensuite les définitions d'alertes, de symptômes et de recommandations que le pack
   précédent ne livre pas, celles que la version plus récente a ajoutées. Les objets et leur historique restent.
4. Arrêter puis démarrer le compte, et vérifier qu'il atteint « Collecting » (INSTALL.fr.md, étape 8).

Si les images précédentes ont été supprimées de `vcfops-approved`, les promouvoir à nouveau depuis le dépôt distant
avec les étapes 3 à 6 de la version précédente ; leurs digests ne changent pas.

## Désinstaller

La désinstallation n'a pas encore été testée. Suivre cet ordre, pour que rien ne collecte avec un pack qui n'existe
plus :

1. VCF Operations, Administration, Integrations, Accounts : arrêter les comptes NSX Federation, puis les supprimer.
2. Facultatif : supprimer ce que le pack a créé en dehors du pack lui-même, à savoir les groupes par fédération
   (INSTALL.fr.md, étape 9) et les règles de notification (étape 10).
3. Administration, Integrations, Repository : sélectionner le pack NSX Federation et le désinstaller. Vérifier dans
   Inventory qu'il ne reste aucun objet du type d'adaptateur NSX Federation ; supprimer ceux qui restent, avec leur
   historique.
4. Sur chaque proxy cloud qui a exécuté le compte, en tant que root :
   `docker rmi $ART/$APPROVED/nsxfederation@<AD_DIGEST>`, et supprimer `/etc/docker/certs.d/<artifactory>` si rien
   d'autre ne récupère d'images depuis Artifactory.
5. Artifactory, quand plus aucune instance de VCF Operations n'utilise le pack : supprimer `nsxfederation` et
   `nsxfederation-pak` de `vcfops-approved`, et la permission de lecture anonyme si le dépôt ne contient rien
   d'autre.

## Sites sans accès à Internet

Sur un site sans aucun accès à Internet, Artifactory ne peut pas joindre Docker Hub. Récupérer les images sur un
hôte connecté, les transférer sous forme de fichiers, et vérifier à l'intérieur que les digests sont toujours ceux
qui ont été enregistrés :

1. **Hôte connecté.** Exécuter l'étape 3 directement sur `docker.io/sorinplaton/...`, sans Artifactory. Garder les
   deux digests, le SHA-256 du pack et les notes de version avec le transfert. Un site qui vérifie les signatures le
   fait ici ([Facultatif : vérifier les signatures](#sites-sans-accès-à-internet-et-vérification-des-signatures)).
2. **Export.** Copier les deux images dans des dossiers avec le transport `dir:`, qui conserve chaque manifeste
   octet pour octet, puis les regrouper dans un seul fichier pour le transfert :

   ```bash
   skopeo copy --all --preserve-digests docker://docker.io/sorinplaton/nsxfederation@$AD_DIGEST      dir:transfer/nsxfederation
   skopeo copy --all --preserve-digests docker://docker.io/sorinplaton/nsxfederation-pak@$PAK_DIGEST dir:transfer/nsxfederation-pak
   tar -cf nsxfederation-$RELEASE.tar -C transfer . && sha256sum nsxfederation-$RELEASE.tar
   ```

   Ne pas utiliser `oci-archive:` : il convertit l'image du pack, un manifeste Docker, en manifeste OCI, et son
   digest change (`sha256:eb35...` est devenu `sha256:00a9...` pendant le test).
3. **Intérieur.** Vérifier le SHA-256 du fichier tar, le décompresser, et faire le push des deux dossiers vers
   `vcfops-approved` avec `skopeo copy --all --preserve-digests dir:<folder> docker://$ART/$APPROVED/<image>:$RELEASE`.
   Vérifier ensuite les digests comme à l'étape 6 : ils doivent correspondre à ceux enregistrés sur l'hôte connecté.
   Des images qui ont les mêmes digests sont les octets qui ont quitté l'hôte connecté.
4. Exécuter les étapes 7 à 9 telles qu'écrites. La vérification par `FEDMP_PAK_SHA256` n'a besoin d'aucun réseau.

Un site qui n'accepte aucun binaire venu de l'extérieur peut construire le pack et son image à partir des sources
(option B de [INSTALL.fr.md](INSTALL.fr.md)), après avoir relu les sources.

## Dépannage

| Symptôme | Cause et correction |
| --- | --- |
| Le digest dans `vcfops-approved` diffère de celui de l'étape 3 | La copie a réécrit l'image, comme l'a fait une copie sans `--all` dans le lab. Refaire la copie avec la commande de l'étape 6 |
| `verify_pak.sh` : `pack checksum: MISMATCH` | Le fichier n'est pas celui dont le SHA-256 a été enregistré à l'étape 7. Reprendre le pack `_site` là où l'étape 7 l'a rangé |
| `toomanyrequests` depuis Artifactory | Limite de Docker Hub sur les récupérations anonymes. Ajouter un compte Docker Hub au dépôt distant |
| Compte `FAILED` après l'installation, message vide | Le proxy cloud n'a pas pu récupérer l'image. Y lancer la récupération de l'étape 8 |
| Le compte échoue sur un seul proxy cloud du groupe, `Failed to download image` dans son `collector.log` | Il manque à ce membre l'autorité ou l'image. Lancer `install/cluster_ca.py --check` sur le groupe ([Groupes de collecteurs](#groupes-de-collecteurs)) |

Les erreurs de la vérification des signatures sont dans
[Facultatif : vérifier les signatures](#dépannage-de-la-vérification-des-signatures).

## Facultatif : vérifier les signatures

Aucune des étapes 1 à 9 n'a besoin de cette section. Elle ajoute un contrôle par-dessus, pour un site qui le
souhaite.

Le workflow de publication signe le `.pak`, l'image du pack et l'image de l'adaptateur avec cosign, sans clé : la
signature nomme ce dépôt, son workflow de publication et le tag de la version, et elle est inscrite dans le journal
de transparence public de Sigstore. Une image qui ne vient pas de ce workflow échoue à la vérification, même si
quelqu'un en a fait le push vers Docker Hub avec un jeton volé. VCF Operations ne lit pas ces signatures
(KB 415279) ; l'organisation les vérifie sur l'hôte de promotion, et le script d'installation peut les vérifier à
nouveau.

La vérification demande :

- cosign 2.4.1 sur l'hôte de promotion, ou Docker pour l'exécuter en conteneur ;
- l'accès de l'hôte de promotion à Sigstore, ci-dessous ;
- les commandes ci-dessous, aux étapes 2, 3 (une fois le pack extrait), 6 et, si on le souhaite, 9.

### Accès réseau pour la vérification des signatures

| Depuis | Vers | Port | Usage |
| --- | --- | --- | --- |
| Hôte de promotion | `tuf-repo-cdn.sigstore.dev`, `rekor.sigstore.dev` | TCP 443 | La racine de confiance de Sigstore et le journal de transparence public |
| Hôte de promotion | `github.com` | TCP 443 | Une seule fois, pour télécharger le paquet de cosign. Il peut aussi passer par un dépôt distant générique d'Artifactory |
| Hôte de promotion | `ghcr.io` et les hôtes vers lesquels il renvoie le téléchargement des couches | TCP 443 | Seulement quand cosign s'exécute à partir de son image (variante Docker ci-dessous, ou `install/verify_pak.sh` avec `FEDMP_VERIFY=1` sans `cosign` installé). L'image peut aussi passer par un dépôt distant d'Artifactory |
| Hôte de promotion | `api.github.com` | TCP 443 | Facultatif : la vérification de la provenance de construction (`gh attestation verify`) |

### Outils et paramètres (étape 2)

Installer cosign depuis sa version publiée :

```bash
# Ubuntu ou Debian
curl -LO https://github.com/sigstore/cosign/releases/download/v2.4.1/cosign_2.4.1_amd64.deb
sudo dpkg -i cosign_2.4.1_amd64.deb

# RHEL, Rocky Linux ou AlmaLinux
sudo rpm -ivh https://github.com/sigstore/cosign/releases/download/v2.4.1/cosign-2.4.1-1.x86_64.rpm
```

cosign lit le magasin de confiance du système. Si Artifactory utilise un certificat émis par une autorité interne,
y ajouter cette autorité :

```bash
sudo cp internal-ca.crt /usr/local/share/ca-certificates/ && sudo update-ca-certificates   # RHEL : /etc/pki/ca-trust/source/anchors/ + update-ca-trust
```

**Docker au lieu de cosign.** Définir cette fonction à côté de la fonction `skopeo` de l'étape 2. `bundle.pem` est
l'ensemble des autorités publiques plus l'autorité interne d'Artifactory, et `dc/config.json` un fichier de
connexion Docker pour Artifactory que seul cosign lit :

```bash
mkdir -p dc && chmod 700 dc
cat /etc/ssl/certs/ca-certificates.crt certs/ca.crt > bundle.pem     # RHEL : /etc/pki/tls/certs/ca-bundle.crt
cosign() { docker run --rm --network host -u "$(id -u)" -e HOME=/tmp -e SSL_CERT_FILE=/w/bundle.pem \
             -e DOCKER_CONFIG=/w/dc -v "$PWD:/w" -w /w ghcr.io/sigstore/cosign/cosign:v2.4.1 "$@"; }
```

Écrire `dc/config.json` une fois les paramètres de l'étape 2 définis, car il utilise `ART`, `ART_USER` et
`ART_TOKEN`, et supprimer le dossier `dc` à la fin :

```bash
printf '{"auths":{"%s":{"auth":"%s"}}}' "$ART" "$(printf '%s:%s' "$ART_USER" "$ART_TOKEN" | base64 -w0)" > dc/config.json
chmod 600 dc/config.json
```

Ajouter deux paramètres à ceux de l'étape 2 :

```bash
SIGNER="https://github.com/sorinplaton/vcf-ops-nsx-federation-mp/.github/workflows/release.yml@refs/tags/v$RELEASE"
ISSUER=https://token.actions.githubusercontent.com
```

`SIGNER` et `ISSUER` sont ce que la signature doit indiquer : construit par le workflow de publication de ce
dépôt, à partir du tag de cette version, sur GitHub Actions. Les notes de version sur GitHub donnent les deux
mêmes valeurs.

### Vérifier les images (après l'étape 3)

*À exécuter sur : l'hôte de promotion, après l'étape 3, avant l'étape 6.* Les deux vérifications passent par
Artifactory : cosign lit la signature stockée à côté de chaque image (tag `sha256-<digest>.sig`), et Artifactory la
sert depuis Docker Hub comme n'importe quel autre tag.

La première vérification porte sur l'image du pack. Son digest couvre chaque octet du `.pak`, de `repack.py` et de
`SHA256SUMS`, si bien qu'elle couvre aussi les fichiers de l'étape 3 :

```bash
cosign login $ART -u "$ART_USER" -p "$ART_TOKEN"
cosign verify --certificate-identity "$SIGNER" --certificate-oidc-issuer "$ISSUER" \
  $ART/$HUB/sorinplaton/nsxfederation-pak@$PAK_DIGEST > /dev/null && echo "pack image: verified"
```

La seconde vérification porte sur l'image de l'adaptateur que désigne le pack, avec le `AD_DIGEST` de l'étape 3 :

```bash
cosign verify --certificate-identity "$SIGNER" --certificate-oidc-issuer "$ISSUER" \
  $ART/$HUB/sorinplaton/nsxfederation@$AD_DIGEST > /dev/null && echo "adapter image: verified"
```

Les deux commandes doivent afficher une ligne qui se termine par `verified`. cosign affiche les contrôles qu'il a
faits : la signature, le certificat qui nomme `SIGNER`, et l'entrée dans le journal de transparence public. Un
échec signifie que l'image n'est pas celle que le workflow de publication a construite pour ce tag : s'arrêter et
ne pas la promouvoir.

À partir de `v1.13.5`, deux autres vérifications sont disponibles. Le SBOM de l'image de l'adaptateur accompagne
l'image sous forme d'attestation signée (tag `sha256-<digest>.att`, servi par Artifactory comme la signature).
cosign vérifie l'attestation et peut écrire le SBOM dans un fichier pour l'outil d'analyse de l'étape 5. La
provenance de construction (SLSA) indique quel commit et quelle exécution du workflow ont construit chaque image.
La CLI GitHub la vérifie auprès de `api.github.com`, par digest, si bien que la vérification s'applique aussi à la
copie dans Artifactory :

```bash
cosign verify-attestation --type cyclonedx --certificate-identity "$SIGNER" --certificate-oidc-issuer "$ISSUER" \
  $ART/$HUB/sorinplaton/nsxfederation@$AD_DIGEST | jq -r '.payload' | base64 -d | jq '.predicate' > adapter.sbom.cdx.json
gh attestation verify oci://docker.io/sorinplaton/nsxfederation@$AD_DIGEST -R sorinplaton/vcf-ops-nsx-federation-mp \
  --signer-workflow sorinplaton/vcf-ops-nsx-federation-mp/.github/workflows/release.yml
```

`jq` vient des paquets de la distribution et `gh` de https://cli.github.com. Les deux vérifications ont été testées
avec `v1.13.5`, la première version qui porte ces attestations.

Les versions jusqu'à `v1.13.2` sont signées avec la clé du projet, et leurs images ne sont que sur `ghcr.io`. Pour
celles-ci, [INSTALL.fr.md](INSTALL.fr.md#vérification-par-clé-versions-jusquà-v1141) donne les commandes avec `cosign.pub`.

### Copier les signatures (étape 6)

skopeo copie les images, pas leurs signatures. Pour vérifier plus tard les images depuis `vcfops-approved`, par
exemple à l'étape 9, copier les signatures après la copie skopeo de l'étape 6 :

```bash
cosign copy $ART/$HUB/sorinplaton/nsxfederation@$AD_DIGEST       $ART/$APPROVED/nsxfederation
cosign copy $ART/$HUB/sorinplaton/nsxfederation-pak@$PAK_DIGEST  $ART/$APPROVED/nsxfederation-pak
```

### Vérification à l'installation (étape 9)

Par défaut, `install/verify_pak.sh` ne vérifie que la somme de contrôle. Avec `FEDMP_VERIFY=1`, il vérifie aussi la
signature de l'image de l'adaptateur que désigne le pack, et celle du `.pak` quand son `.sigstore.json` de la
version GitHub se trouve à côté de lui (un pack `_site` n'en a pas). Il a alors besoin de `cosign`, ou de Docker
pour exécuter l'image de cosign 2.4.1, et d'un accès à Sigstore et au registre désigné par `FEDMP_IMAGE_REPO`.
`FEDMP_IMAGE_REPO` et `FEDMP_RELEASE` ne s'appliquent qu'avec `FEDMP_VERIFY=1`. Tout échec arrête l'installation.
Faire pointer `FEDMP_IMAGE_REPO` vers `vcfops-approved` une fois les signatures copiées ; la valeur par défaut est
`ghcr.io/sorinplaton/nsxfederation`, où le même digest est signé.

```bash
export FEDMP_PAK_SHA256=<the SHA-256 of step 7>
export FEDMP_VERIFY=1 FEDMP_IMAGE_REPO=$ART/$APPROVED/nsxfederation    # seulement après le cosign copy ci-dessus
export FEDMP_RELEASE=<version, ex. 1.14.4>                            # facultatif : refuse les signatures des autres versions
install/verify_pak.sh NSXFederation_${V}_site.pak                     # doit se terminer sans erreur
install/install_unsigned.sh NSXFederation_${V}_site.pak
```

### Sites sans accès à Internet et vérification des signatures

cosign ne peut pas joindre Sigstore depuis l'intérieur d'un site sans accès à Internet. Exécuter les vérifications
de [Vérifier les images](#vérifier-les-images-après-létape-3) sur l'hôte connecté, sur `docker.io/sorinplaton/...`,
et garder la sortie de `cosign verify` avec le transfert. À l'intérieur, des images qui ont les mêmes digests sont
les octets dont les signatures y ont été vérifiées. Laisser `FEDMP_VERIFY` non défini ou à `0` à l'intérieur.

### Dépannage de la vérification des signatures

| Symptôme | Cause et correction |
| --- | --- |
| `cosign verify` : `no signatures found` | Le tag de la signature n'est pas passé. Vérifier que le dépôt distant liste `sha256-<digest>.sig` pour l'image, ou vérifier directement sur `docker.io/sorinplaton/...` depuis une machine qui accède à Internet. Dans `vcfops-approved`, les signatures ne sont présentes qu'après `cosign copy` |
| `cosign verify` : `none of the expected identities matched` | `SIGNER` nomme un autre tag que celui à partir duquel l'image a été construite, ou l'image n'a pas été construite par le workflow de publication. Comparer avec les notes de version |
| `verify_pak.sh` : `cannot verify: neither cosign nor docker is installed` | `FEDMP_VERIFY=1` est défini sur un hôte sans cosign ni Docker. Installer l'un des deux, ou laisser `FEDMP_VERIFY` non défini |

### Vérifications des signatures testées

Toutes avec cosign 2.4.1, via l'Artifactory du lab (JFrog Container Registry 7.161.26) :

- 2026-11-26 : l'image de l'adaptateur `v1.13.1` (depuis un dépôt distant de `ghcr.io`), signature vérifiée avec
  la clé de cette version.
- 2026-11-26 : `v1.13.3`, signatures sans clé de l'image du pack et de l'image de l'adaptateur vérifiées via
  Artifactory, comme ci-dessus.
- 2026-11-26 : `v1.13.5`, signatures sans clé des deux images et attestation SBOM signée (46 composants) vérifiées
  via Artifactory, et provenance de construction de la copie Docker Hub vérifiée avec `gh attestation verify`.
- 2026-11-26 : `v1.13.6`, les deux signatures sans clé, l'attestation SBOM et la provenance vérifiées. Puis la
  vérification à l'installation : signatures copiées dans `vcfops-approved` avec `cosign copy`, et `verify_pak.sh`
  avec `FEDMP_PAK_SHA256`, `FEDMP_VERIFY=1` et `FEDMP_IMAGE_REPO` pointant vers `vcfops-approved` a réussi ; avec
  la somme de contrôle d'un autre fichier, il a refusé le pack.
- 2026-11-27 : `v1.13.7`, les deux signatures vérifiées avec Docker seul sur l'hôte de promotion.

## Ce qui a été testé

Le 2026-11-26, sur un JFrog Container Registry 7.161.26 avec PostgreSQL, derrière nginx avec un certificat émis
par une autorité de test, avec skopeo 1.25.1. Chaque version est aussi passée par la vérification facultative des
signatures ; ces résultats sont dans [Vérifications des signatures testées](#vérifications-des-signatures-testées).

- Une image Docker Hub récupérée via un dépôt distant Docker Hub : même digest que sur Docker Hub.
- L'image publiée de l'adaptateur `v1.13.1` récupérée via un dépôt distant (de `ghcr.io`, le seul emplacement où elle
  était publiée à ce moment).
- La version `v1.13.3`, la première publiée sur Docker Hub, passée par les étapes 3, 6 et 7 telles qu'écrites :
  image du pack récupérée via le dépôt distant Docker Hub et pack extrait (somme de contrôle OK), les deux images
  promues avec les mêmes digests (`nsxfederation-pak` `sha256:1ff264cf...`, `nsxfederation` `sha256:bd533626...`),
  pack réécrit vers le dépôt des images approuvées avec le digest de l'adaptateur inchangé.
- Les deux images copiées dans un dépôt local avec `skopeo copy --all --preserve-digests` : mêmes digests. Sans
  `--all`, l'image du pack est sortie avec un autre digest ; c'est pourquoi l'étape 6 l'utilise.
- Le pack extrait de l'image du pack dans Artifactory, somme de contrôle OK, et réécrit avec `repack.py` vers le
  dépôt local.
- Docker seul, avec Docker Engine 29.6.2 et le magasin d'images containerd : les deux images `v1.13.5` récupérées
  sur Docker Hub par digest, taguées et envoyées (push) vers un registre de test ont gardé leurs digests. Le pack
  extrait avec `docker create` et `docker cp` a passé sa somme de contrôle.
- Le transfert sans accès à Internet : les deux images `v1.13.5` passées par des dossiers `dir:` et un fichier tar
  vers un registre de test, mêmes digests. Via `oci-archive:`, l'image du pack est sortie avec un autre digest.
- `verify_pak.sh` avec `FEDMP_PAK_SHA256` : la bonne valeur passe, toute autre valeur arrête l'installation, avec
  et sans `FEDMP_VERIFY`.
- La version `v1.13.6` via l'Artifactory du lab, étapes 2 à 7 : image du pack `sha256:e241b3f2...` et image de
  l'adaptateur `sha256:15cd0535...`, les deux images promues avec les mêmes digests, pack réécrit avec le digest de
  l'adaptateur inchangé. La vérification de l'étape 9 avant l'activation de l'option a été faite avec la
  vérification facultative des signatures ([Vérifications des signatures testées](#vérifications-des-signatures-testées)) ;
  avec la somme de contrôle d'un autre fichier, elle a refusé le pack.

Le 2026-11-27, avec VCF Operations 9.1.2.0 et Docker seul sur l'hôte de promotion (Docker Engine 29.6.2, sans
skopeo) :

- La version `v1.13.5` de bout en bout : Read anonyme sur `vcfops-approved` réglé dans l'interface (l'édition
  gratuite n'a pas d'API pour cela), récupération par le proxy cloud sans identifiant, installation du pack
  `_site`, et compte en collecte depuis `vcfops-approved` avec des métriques sur chaque objet.
- Retour arrière de `v1.13.5` vers `v1.13.3` via Artifactory : installation terminée, le proxy cloud a récupéré
  lui-même l'image précédente après l'arrêt et le démarrage du compte, et la collecte a repris. Puis `v1.13.5` de
  nouveau.
- Sans lecture anonyme : avec le pack pointant vers un dépôt qui refuse les récupérations anonymes, le compte a
  échoué (`Failed to download image`) ; après une récupération avec un identifiant en root sur le proxy cloud,
  puis une déconnexion, il a démarré et collecté.
- La version `v1.13.7`, la première sur la base Wolfi, via l'Artifactory du lab avec Docker seul : les deux images
  promues avec les mêmes digests, récupération par le proxy cloud sans
  identifiant, installation du pack `_site`, et compte en collecte depuis `vcfops-approved` avec des métriques sur
  chaque objet.

Le 2026-11-28, avec VCF Operations 9.1.2.0, NSX 9.1.1 et le registre du lab (pas Artifactory) :

- La version 1.14.0, construite comme bêta de lab `1.14.0-beta.1`, installée par-dessus `v1.13.7` avec
  `install_unsigned.sh` et le téléversement dans l'interface : mêmes objets, aucun doublon, et compte en collecte
  après le redémarrage que fait le script.
- Retour arrière de celle-ci vers `v1.13.7`, une version de pack inférieure (1.13.0), de la même façon : installé,
  réglage désactivé une fois l'installation terminée, compte redémarré et en collecte. Le détail est dans
  [BETA-LAB.md](BETA-LAB.md#findings-of-the-lab-run-2026-11-28-nsx-911-vcf-operations-912) (en anglais).

Pas encore testé :

- La désinstallation.
- Un identifiant de registre enregistré sur le proxy cloud pour l'utilisateur du collecteur.
- JFrog Xray, l'API de promotion d'Artifactory Pro et la méthode d'accès Subdomain.
- La promotion avec Docker seul ([Docker seul](#docker-seul)) sur un Docker Engine antérieur à la version 29 ou
  avec le magasin d'images classique.
