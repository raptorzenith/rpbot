"""Guide KUROBIKA
À l'arrêt, conserver un instantané SQLite avant le premier démarrage.
Pour revenir en arrière, restaurer cet instantané et l'ancienne version
ensemble (les opérations ultérieures ne seront plus disponibles).
/configurer_rp previsualiser:True puis ajouter chaque salon voulu séparément.
/reglage prend une valeur JSON, par exemple emplois {"garde":10,"mage":20},
delai 3600 (secondes), rythme 2, fuseau "Europe/Paris" (tzdata ou UTC),
meteo "Brume", roles:ID ["ID_ROLE"], moderation "off", "avertir" ou "supprimer".
Les rôles du salon et de sa catégorie se cumulent. Vérifier les accès au palais.
Pour carte, calendrier, missions ou registre, saisir un ID de salon entre guillemets.
/reglage cle:journal affiche les dernières opérations. Le rythme 0 fige le calendrier.
Les groupes de quête se forment par nom commun, la progression reste individuelle.
Pour un décès, archiver via /fiche supprimer avec le motif Décès.
Vérifier hors ligne avec python -B bot.py --tests avant le démarrage.
Les messages directs sont visibles avant contrôle. Suppression facultative
avec Gérer les messages. Prévoir Voir, Envoyer, Intégrer des liens et,
pour les fils, Envoyer dans les fils. Aucun droit administrateur nécessaire.
"""
import asyncio
import functools
from types import SimpleNamespace
import secrets
import sys
import time
from typing import Literal
from zoneinfo import ZoneInfo

import io
import json
import logging
import os
import re
import sqlite3
import unicodedata
from collections.abc import Mapping
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

import discord
from discord import app_commands
from discord.ext import commands


DATABASE_PATH = Path(os.getenv("RPBOT_DB_PATH", "rpbot.sqlite3"))
AUTHORIZED_GUILD_ID = 1582222402958659646
DEVELOPER_USER_ID = 1257382357028180044
logger = logging.getLogger(__name__)


def configure_role_ids() -> dict[str, int | None]:
    return {
        "Habitant": 1582223242549272656,
        "Visiteur": 1582225213909631078,
        "Les dieux": 1582764974890164376,
        "Les cavaliers de l'Apocalypse": 1582768572374196264,
        "Famille Royale": 1582768632922898544,
        "Impératrice": 1582856018650464387,
        "Bras droit de l’Impératrice": 1582856269021319229,
        "Conseiller impérial": 1582856522164207727,
        "Intendant du palais": 1582856645946507535,
        "Garde impériale": 1582856660135977121,
        "Personnel du palais": 1582856674455068722,
        "Invité du palais": 1582865536767754300,
        "Male": 1582225218611454083,
        "Femelle": 1582225221954310286,
        "Unique": 1582916255327723610,
        "Félin": 1582225390628245615,
        "Canin": 1582225400136863784,
        "Loup humanoïde": 1582916901925814493,
        "Équin": 1582225437545857034,
        "Aviaire": 1582225446676987984,
        "Reptile": 1582225455417794640,
        "Divinité": 1582441405458948136,
        "Dieu": 1582836450980921505,
        "Omniscient": 1582916310269042879,
        "Hybride": 1582916883361829035,
        "Triple sang inconnu": 1582917317090742392,
        "Nephilim": 1582917281103618058,
        "12-15 ans": 1582225507448127569,
        "16-18 ans": 1582225599882203267,
        "19-25 ans": 1582225687690092594,
        "25 ans +": 1582225730513797305,
        "Médecin": 1582901422431928320,
        "Herboriste": 1582901426625978508,
        "Alchimiste": 1582901429901992026,
        "Développeur informatique": 1582901473086279700,
        "Marchand": 1582901703366283366,
        "Artisan": 1582901764657651782,
        "Aubergiste": 1582901793136967750,
        "Journaliste": 1582901816654438442,
        "Détective privé": 1582901838032797846,
        "Artiste": 1582901857741701137,
        "Ancien chevalier": 1582916916408746116,
        "Chirurgien": 1582916930589691904,
        "Scientifique": 1582916943537770496,
        "Exécuteur de l’Ombre": 1582916956485591152,
        "Chasseur de primes arcaniques": 1582916975850426428,
        "Hors la loi": 1583229917515223190,
    }


ROLE_IDS = configure_role_ids()

CHARACTER_STATUS_LABELS = {
    "pending": "En attente",
    "revision": "À modifier",
    "active": "Validé",
    "rejected": "Refusé",
    "dead": "Décédé", "deceased": "Décédé",
    "archived": "Archivé",
}

PROFILE_PAGES = (
    (
        "identity",
        "Identité",
        """# 🐾・FICHE DE PERSONNAGE・🌸
━━━━━━━━━━━━━━━━━━━━━━
## 📋・IDENTITÉ
**Nom :**
**Prénom :**
**Surnom :**
**Âge :**
**Sexe :**
**Race :**
**Espèce :**
**Date de naissance :**
**Lieu de naissance :**""",
    ),
    (
        "appearance",
        "Apparence physique",
        """## 🪞・APPARENCE PHYSIQUE
**Taille :**
**Poids :**
**Couleur des yeux :**
**Couleur du pelage / des écailles :**
**Couleur des cheveux :**
**Style vestimentaire :**
**Signes distinctifs :**
**Description physique :**""",
    ),
    (
        "personality",
        "Personnalité",
        """## 🧠・PERSONNALITÉ
**Caractère :**
**Qualités :**
**Défauts :**
**Aime :**
**N'aime pas :**
**Peurs / Phobies :**
**Passions :**
**Habitudes :**""",
    ),
    (
        "daily_life",
        "Vie quotidienne",
        """## 🏙️・VIE QUOTIDIENNE
**Métier / Études :**
**Lieu de résidence :**
**Numéro de chambre :**
**Groupe :**
**Compétences :**
**Faiblesses :**
**Objets personnels :**""",
    ),
    (
        "relationships",
        "Relations",
        """## 🤝・RELATIONS
**Famille :**
**Amis :**
**Ennemis :**
**Situation amoureuse :**
**Autres relations :**""",
    ),
    (
        "story",
        "Histoire",
        """## 📖・HISTOIRE
**Passé du personnage :**
À compléter...
**Raison de son arrivée en ville :**
À compléter...
**Objectifs / Rêves :**
À compléter...""",
    ),
    (
        "illustration",
        "Illustration",
        """## 🎨・ILLUSTRATION
**Image(s) de référence du personnage (URL) :**
Ajoute une ou plusieurs URL d'image ici. Après la création, tu pourras aussi
utiliser `/fiche ajouter_image` pour joindre une image directement.""",
    ),
    (
        "out_of_roleplay",
        "Hors roleplay",
        """## 🎭・HORS ROLEPLAY
**Pseudo Discord :**
**Disponibilités :**
**Limites RP :**
**Informations complémentaires :**""",
    ),
)


def connect_database(path=None) -> sqlite3.Connection:
    connection = sqlite3.connect(path or DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    return connection


@contextmanager
def database_connection(path=None) -> Iterator[sqlite3.Connection]:
    connection = connect_database(path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize_database(path=None) -> None:
    path = path or DATABASE_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    with database_connection(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS characters (
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                concept TEXT NOT NULL,
                personality TEXT NOT NULL,
                backstory TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'revision', 'active', 'rejected', 'archived')),
                profile_data TEXT NOT NULL DEFAULT '{}',
                publication_channel_id INTEGER,
                publication_message_id INTEGER,
                publication_extra_message_ids TEXT NOT NULL DEFAULT '[]',
                review_channel_id INTEGER,
                review_message_id INTEGER,
                validated_by INTEGER,
                validated_at TEXT,
                staff_notes TEXT,
                PRIMARY KEY (guild_id, user_id)
            )
            """
        )
        character_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(characters)")
        }
        if "status" not in character_columns:
            connection.execute(
                """
                ALTER TABLE characters ADD COLUMN status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'revision', 'active', 'rejected', 'archived'))
                """
            )
        character_migrations = {
            "profile_data": "TEXT NOT NULL DEFAULT '{}'",
            "publication_channel_id": "INTEGER",
            "publication_message_id": "INTEGER",
            "publication_extra_message_ids": "TEXT NOT NULL DEFAULT '[]'",
            "review_channel_id": "INTEGER",
            "review_message_id": "INTEGER",
            "validated_by": "INTEGER",
            "validated_at": "TEXT",
            "staff_notes": "TEXT",
        }
        for column, definition in character_migrations.items():
            if column not in character_columns:
                connection.execute(
                    f"ALTER TABLE characters ADD COLUMN {column} {definition}"
                )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS rp_channels (
                guild_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                PRIMARY KEY (guild_id, channel_id)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS fiche_channels (
                guild_id INTEGER PRIMARY KEY,
                channel_id INTEGER NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS fiche_review_channels (
                guild_id INTEGER PRIMARY KEY,
                channel_id INTEGER NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS character_announcement_channels (
                guild_id INTEGER PRIMARY KEY,
                channel_id INTEGER NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS character_deletion_channels (
                guild_id INTEGER PRIMARY KEY,
                channel_id INTEGER NOT NULL
            )
            """
        )
        migrate(connection)


def extract_profile_field(text: str, label: str) -> str:
    lines = text.splitlines()
    for index, line in enumerate(lines):
        normalized = line.replace("**", "").strip()
        field_name, separator, value = normalized.partition(":")
        if separator and field_name.strip().casefold() == label.casefold():
            if value.strip():
                return value.strip()
            for following_line in lines[index + 1 :]:
                candidate = following_line.strip()
                if not candidate:
                    continue
                if candidate.startswith(("**", "#", "━━")):
                    break
                return candidate
    return ""


async def update_member_nickname(
    member: discord.Member,
    profile_data: Mapping[str, object],
) -> str | None:
    identity = profile_data.get("identity")
    if not isinstance(identity, str):
        return " Le pseudo Discord n'a pas changé : le prénom ou le nom manque dans la fiche."

    first_name = extract_profile_field(identity, "Prénom")
    surname = extract_profile_field(identity, "Nom")
    if not first_name or not surname:
        return " Le pseudo Discord n'a pas changé : renseigne le prénom et le nom dans la fiche."

    nickname = f"{first_name} {surname}".strip()
    if len(nickname) > 32:
        return (
            " Le pseudo Discord n'a pas changé : le prénom et le nom dépassent "
            "la limite Discord de 32 caractères."
        )

    try:
        await member.edit(
            nick=nickname,
            reason="Fiche personnage validée",
        )
    except discord.Forbidden:
        logger.warning(
            "Impossible de modifier le pseudo du membre %s sur le serveur %s : "
            "permission insuffisante ou rôle du bot trop bas.",
            member.id,
            member.guild.id,
        )
        return (
            " La fiche est validée, mais je n'ai pas pu modifier son pseudo. "
            "Vérifie ma permission « Gérer les pseudos » et la position de mon "
            "rôle dans la hiérarchie."
        )
    except discord.HTTPException:
        logger.exception(
            "Échec de la modification du pseudo du membre %s sur le serveur %s.",
            member.id,
            member.guild.id,
        )
        return " La fiche est validée, mais Discord a refusé la modification du pseudo."
    return None


def normalize_role_field(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    without_accents = "".join(
        character for character in decomposed
        if not unicodedata.combining(character)
    )
    return " ".join(without_accents.replace("’", "'").split())


def profile_roles_for_character(
    profile_data: dict[str, object],
) -> tuple[list[str], list[str]]:
    identity = profile_data.get("identity")
    if not isinstance(identity, str):
        identity = ""

    roles = ["Habitant"]
    missing_fields = []
    field_mappings = (
        (
            "Race",
            {
                "Félin": "Félin",
                "Canin": "Canin",
                "Loup humanoïde": "Loup humanoïde",
                "Équin": "Équin",
                "Aviaire": "Aviaire",
                "Reptile": "Reptile",
                "Divinité": "Divinité",
                "Dieu": "Dieu",
                "Omniscient": "Omniscient",
                "Hybride": "Hybride",
                "Triple sang inconnu": "Triple sang inconnu",
                "Nephilim": "Nephilim",
            },
        ),
        (
            "Sexe",
            {
                "Male": "Male",
                "Mâle": "Male",
                "Femelle": "Femelle",
                "Unique": "Unique",
            },
        ),
    )
    for field_name, mapping in field_mappings:
        value = extract_profile_field(identity, field_name)
        normalized_mapping = {
            normalize_role_field(alias): role_name
            for alias, role_name in mapping.items()
        }
        role_name = normalized_mapping.get(normalize_role_field(value))
        if role_name is None:
            missing_fields.append(field_name)
        elif role_name not in roles:
            roles.append(role_name)

    age = extract_profile_field(identity, "Âge").strip().casefold()
    age_categories = {
        "12-15 ans": "12-15 ans",
        "16-18 ans": "16-18 ans",
        "19-25 ans": "19-25 ans",
        "25 ans +": "25 ans +",
    }
    age_role = age_categories.get(age)
    if age_role is None:
        match = re.fullmatch(r"(\d{1,3})(?:\s*ans?)?", age)
        if match:
            age_value = int(match.group(1))
            if 12 <= age_value <= 15:
                age_role = "12-15 ans"
            elif 16 <= age_value <= 18:
                age_role = "16-18 ans"
            elif 19 <= age_value <= 24:
                age_role = "19-25 ans"
            elif age_value >= 25:
                age_role = "25 ans +"
    if age_role is None:
        missing_fields.append("Âge")
    elif age_role not in roles:
        roles.append(age_role)

    group_value = profile_data.get("daily_life")
    if isinstance(group_value, str):
        group_value = extract_profile_field(group_value, "Groupe")
        group_roles = {
            normalize_role_field("Les dieux"): "Les dieux",
            normalize_role_field("Les cavaliers de l'Apocalypse"): (
                "Les cavaliers de l'Apocalypse"
            ),
            normalize_role_field("Famille Royale"): "Famille Royale",
        }
        for group in re.split(r"[,;/|]", group_value):
            role_name = group_roles.get(normalize_role_field(group))
            if role_name is not None and role_name not in roles:
                roles.append(role_name)

    daily_life = profile_data.get("daily_life")
    if isinstance(daily_life, str):
        occupation = extract_profile_field(daily_life, "Métier / Études")
        occupation_roles = {
            normalize_role_field(role_name): role_name
            for role_name in (
                "Médecin",
                "Herboriste",
                "Alchimiste",
                "Développeur informatique",
                "Marchand",
                "Artisan",
                "Aubergiste",
                "Journaliste",
                "Détective privé",
                "Artiste",
                "Ancien chevalier",
                "Chirurgien",
                "Scientifique",
                "Exécuteur de l’Ombre",
                "Chasseur de primes arcaniques",
            )
        }
        occupation_role = occupation_roles.get(normalize_role_field(occupation))
        if occupation_role is not None and occupation_role not in roles:
            roles.append(occupation_role)

    return roles, missing_fields


def get_configured_role(
    guild: discord.Guild,
    role_name: str,
) -> discord.Role | None:
    role_id = ROLE_IDS.get(role_name)
    if role_id is None:
        logger.warning("L'ID du rôle %s n'est pas configuré dans ROLE_IDS.", role_name)
        return None
    return guild.get_role(role_id)


async def assign_profile_roles(
    member: discord.Member,
    profile_data: dict[str, object],
) -> tuple[list[str], list[str], list[str]]:
    role_names, missing_fields = profile_roles_for_character(profile_data)
    roles = []
    missing_roles = []
    for role_name in role_names:
        role = get_configured_role(member.guild, role_name)
        if role is None:
            missing_roles.append(role_name)
        else:
            roles.append(role)

    if missing_roles:
        logger.error(
            "Rôles Discord introuvables sur le serveur %s : %s.",
            member.guild.id,
            ", ".join(missing_roles),
        )

    roles_to_add = [role for role in roles if role not in member.roles]
    if roles_to_add:
        try:
            await member.add_roles(
                *roles_to_add,
                reason="Fiche personnage validée",
            )
        except discord.Forbidden:
            logger.exception(
                "Permission insuffisante pour attribuer les rôles du personnage "
                "au membre %s sur le serveur %s.",
                member.id,
                member.guild.id,
            )
            return [], missing_fields, [
                "Je n'ai pas pu attribuer les rôles : vérifie ma permission "
                "« Gérer les rôles » et la position de mon rôle dans la hiérarchie."
            ]
        except discord.HTTPException:
            logger.exception(
                "Échec de l'attribution des rôles au membre %s sur le serveur %s.",
                member.id,
                member.guild.id,
            )
            return [], missing_fields, [
                "Discord n'a pas accepté l'attribution des rôles ; réessaie."
            ]

    errors = []
    if missing_roles:
        errors.append(
            "Rôles introuvables sur le serveur : " + ", ".join(missing_roles) + "."
        )
    return [role.name for role in roles], missing_fields, errors


async def remove_visitor_role(member: discord.Member) -> str | None:
    visitor_role_id = ROLE_IDS["Visiteur"]
    if visitor_role_id is None:
        logger.warning("L'ID du rôle Visiteur n'est pas configuré dans ROLE_IDS.")
        return (
            " Je n'ai pas pu vérifier le rôle « Visiteur » : configure son ID "
            "dans `configure_role_ids()`."
        )
    visitor_role = get_configured_role(member.guild, "Visiteur")
    if visitor_role is None:
        logger.warning(
            "Le rôle Visiteur configuré (ID %s) est introuvable sur le serveur %s.",
            visitor_role_id,
            member.guild.id,
        )
        return (
            " Je n'ai pas trouvé le rôle « Visiteur » configuré sur le serveur ; "
            "vérifie son ID dans `configure_role_ids()`."
        )
    if visitor_role not in member.roles:
        return None

    try:
        await member.remove_roles(
            visitor_role,
            reason="Fiche personnage validée",
        )
    except discord.Forbidden:
        logger.warning(
            "Impossible de retirer le rôle Visiteur au membre %s sur le serveur %s : "
            "permission insuffisante ou rôle du bot trop bas.",
            member.id,
            member.guild.id,
        )
        return (
            " Je n'ai pas pu retirer le rôle « Visiteur » : vérifie ma permission "
            "« Gérer les rôles » et la position de mon rôle dans la hiérarchie."
        )
    except discord.HTTPException:
        logger.exception(
            "Échec du retrait du rôle Visiteur au membre %s sur le serveur %s.",
            member.id,
            member.guild.id,
        )
        return " Discord n'a pas accepté le retrait du rôle « Visiteur »."
    return None


def split_discord_text(text: str, limit: int = 1600) -> list[str]:
    chunks = []
    remaining = text.strip()
    while remaining:
        if len(remaining) <= limit:
            chunks.append(remaining)
            break
        boundary = remaining.rfind("\n", 0, limit)
        if boundary <= 0:
            boundary = limit
        chunks.append(remaining[:boundary].rstrip())
        remaining = remaining[boundary:].lstrip()
    return chunks


def profile_document(profile_data: dict[str, object]) -> str:
    sections = []
    for key, _, _ in PROFILE_PAGES:
        content = profile_data.get(key)
        if key == "illustration":
            content = content if isinstance(content, str) else ""
            uploaded_images = profile_data.get("uploaded_images")
            if isinstance(uploaded_images, list):
                image_urls = [
                    image_url
                    for image_url in uploaded_images
                    if isinstance(image_url, str) and image_url.strip()
                ]
                if image_urls:
                    illustration = content.strip() or "## 🎨・ILLUSTRATION"
                    content = (
                        f"{illustration}\n\n**Images jointes :**\n"
                        + "\n".join(image_urls)
                    )
        if isinstance(content, str) and content.strip():
            sections.append(content.strip())
    return "\n\n━━━━━━━━━━━━━━━━━━━━━━\n\n".join(sections) + (
        "\n\n━━━━━━━━━━━━━━━━━━━━━━\n🐾🌸・RP KUROBIKA・🌸🐾"
        if sections
        else ""
    )


def profile_content_chunks(
    character_name: str,
    profile_data: dict[str, object],
    concept: str,
    personality: str,
    backstory: str,
) -> list[str]:
    profile_content = profile_document(profile_data)
    if not profile_content:
        profile_content = (
            f"## 🐾・FICHE DE PERSONNAGE・🌸\n"
            f"**Nom :** {character_name}\n"
            f"**Concept :** {profile_data.get('concept', concept or '—')}\n"
            f"**Personnalité :** {profile_data.get('personality', personality or '—')}\n"
            f"**Histoire :** {profile_data.get('backstory', backstory or '—')}"
        )
    return split_discord_text(profile_content, limit=1100)


def profile_publication_contents(
    character_name: str,
    profile_data: Mapping[str, object],
    owner: discord.Member | discord.User,
    status: str,
    validated_by: discord.Member | discord.User | None,
    validated_at: str | None,
    remarks: str | None,
    concept: str,
    personality: str,
    backstory: str,
    habitant_role: discord.Role | None = None,
) -> list[str]:
    chunks = profile_content_chunks(
        character_name,
        profile_data,
        concept,
        personality,
        backstory,
    )
    staff_lines = (
        f"**Statut :** {CHARACTER_STATUS_LABELS[status]}",
        f"**Validé par :** {validated_by.mention if validated_by else '—'}",
        f"**Date de validation :** {discord_timestamp(validated_at)}",
        f"**Remarques :** {remarks or '—'}",
    )
    first_content = (
        f"Fiche de {owner.mention} — **{character_name}**\n"
        + (
            f"**Rôle :** {habitant_role.mention}\n"
            if status == "active" and habitant_role is not None
            else ""
        )
        + "\n".join(staff_lines)
        + f"\n\n{chunks[0]}"
    )
    return [first_content, *chunks[1:]]


def build_character_embed(
    name: str,
    concept: str,
    personality: str,
    backstory: str,
    status: str,
) -> discord.Embed:
    embed = discord.Embed(
        title=name,
        description=concept or "Fiche de personnage",
        color=discord.Color.blurple(),
    )
    if personality:
        embed.add_field(name="Personnalité", value=personality[:1024], inline=False)
    if backstory:
        embed.add_field(name="Histoire", value=backstory[:1024], inline=False)
    embed.add_field(
        name="Statut",
        value=CHARACTER_STATUS_LABELS[status],
        inline=False,
    )
    return embed


def discord_timestamp(value: str | None) -> str:
    if not value:
        return "—"
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        logger.warning("Date de validation invalide en base : %r.", value)
        return value
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return f"<t:{int(parsed.timestamp())}:F>"


def find_habitant_role(guild: discord.Guild | None) -> discord.Role | None:
    if guild is None:
        return None
    return get_configured_role(guild, "Habitant")


def discord_message_url(guild_id: int, channel_id: int, message_id: int) -> str:
    return f"https://discord.com/channels/{guild_id}/{channel_id}/{message_id}"


FORUM_STATUS_TAGS = {
    "active": "validé",
    "archived": "archivé",
}


def find_forum_status_tag(
    forum: discord.ForumChannel,
    status: str,
) -> discord.ForumTag | None:
    tag_name = FORUM_STATUS_TAGS.get(status)
    if tag_name is None:
        return None
    return next(
        (
            tag
            for tag in forum.available_tags
            if tag.name.casefold() == tag_name
        ),
        None,
    )


async def set_forum_thread_status_tag(
    thread: discord.Thread,
    status: str,
) -> bool:
    forum = thread.parent
    if forum is None and thread.parent_id is not None:
        try:
            forum = await bot.fetch_channel(thread.parent_id)
        except discord.HTTPException:
            logger.exception(
                "Impossible de récupérer le forum parent du fil %s.",
                thread.id,
            )
            return False
    if not isinstance(forum, discord.ForumChannel):
        return True

    managed_tags = [
        tag
        for tag in forum.available_tags
        if tag.name.casefold() in FORUM_STATUS_TAGS.values()
    ]
    desired_tag = find_forum_status_tag(forum, status)
    if status in FORUM_STATUS_TAGS and desired_tag is None:
        logger.error(
            "Le tag de forum « %s » est introuvable dans le forum %s.",
            FORUM_STATUS_TAGS[status],
            forum.id,
        )
        return False

    managed_tag_ids = {tag.id for tag in managed_tags}
    applied_tags = [
        tag for tag in thread.applied_tags if tag.id not in managed_tag_ids
    ]
    if desired_tag is not None:
        applied_tags.append(desired_tag)
    if {tag.id for tag in applied_tags} == {
        tag.id for tag in thread.applied_tags
    }:
        return True

    try:
        await thread.edit(
            applied_tags=applied_tags,
            reason="Statut de la fiche personnage mis à jour",
        )
    except discord.HTTPException:
        logger.exception(
            "Impossible d'appliquer le tag du statut « %s » au fil %s.",
            status,
            thread.id,
        )
        return False
    return True


async def update_profile_status_message(
    channel_id: int,
    message_id: int,
    status: str,
    validated_by_id: int | None,
    validated_at: str | None,
    remarks: str | None,
) -> bool:
    try:
        target = bot.get_channel(channel_id)
        if target is None:
            target = await bot.fetch_channel(channel_id)
        if not isinstance(target, (discord.TextChannel, discord.Thread)):
            logger.error("Le canal enregistré pour la fiche n'est pas éditable.")
            return False

        message = await target.fetch_message(message_id)
        validated_by = f"<@{validated_by_id}>" if validated_by_id else "—"
        staff_lines = (
            f"**Statut :** {CHARACTER_STATUS_LABELS[status]}",
            f"**Validé par :** {validated_by}",
            f"**Date de validation :** {discord_timestamp(validated_at)}",
            f"**Remarques :** {remarks or '—'}",
        )
        prefixes = (
            "**Statut :**",
            "**Validé par :**",
            "**Date de validation :**",
            "**Remarques :**",
        )
        lines = message.content.splitlines()
        for prefix, staff_line in zip(prefixes, staff_lines):
            for index, line in enumerate(lines):
                if line.startswith(prefix):
                    lines[index] = staff_line
                    break
            else:
                lines.insert(1, staff_line)
        await message.edit(
            content="\n".join(lines),
            allowed_mentions=discord.AllowedMentions.none(),
        )
        if isinstance(target, discord.Thread):
            return await set_forum_thread_status_tag(target, status)
    except discord.NotFound as error:
        with database_connection() as connection:
            connection.execute(
                """
                UPDATE characters
                SET publication_channel_id = NULL, publication_message_id = NULL
                WHERE status!='archived' AND publication_channel_id = ? AND publication_message_id = ?
                """,
                (channel_id, message_id),
            )
            connection.execute(
                """
                UPDATE characters
                SET review_channel_id = NULL, review_message_id = NULL
                WHERE status!='archived' AND review_channel_id = ? AND review_message_id = ?
                """,
                (channel_id, message_id),
            )
        logger.warning(
            "La publication %s dans le canal ou fil %s est introuvable "
            "(code Discord %s) ; sa référence a été retirée.",
            message_id,
            channel_id,
            error.code,
        )
        return False
    except discord.HTTPException:
        logger.exception(
            "Impossible de mettre à jour le statut de la publication %s.",
            message_id,
        )
        return False
    return True


async def notify_status_change(
    member: discord.Member | discord.User,
    changed_by: discord.Member | discord.User,
    guild_name: str,
    character_name: str,
    status: str,
    remarks: str | None,
    validated_at: str | None = None,
) -> tuple[bool, bool]:
    status_label = CHARACTER_STATUS_LABELS[status]
    notes = remarks or "Aucune"
    validation_date = (
        f"\nDate de validation : {discord_timestamp(validated_at)}"
        if validated_at
        else ""
    )
    member_message = (
        f"Le statut de ta fiche « {character_name} » sur **{guild_name}** "
        f"est maintenant {status_label}.\n"
        f"Modifié par : {changed_by.display_name}\n"
        f"Remarques : {notes}{validation_date}"
    )
    developer_message = (
        f"Le statut de la fiche « {character_name} » de {member.display_name} "
        f"sur **{guild_name}** est maintenant {status_label}.\n"
        f"Modifié par : {changed_by.display_name}\n"
        f"Remarques : {notes}{validation_date}"
    )

    async def send_dm(
        recipient: discord.Member | discord.User,
        content: str,
        description: str,
    ) -> bool:
        try:
            await recipient.send(content)
        except discord.Forbidden:
            logger.warning(
                "Impossible d'envoyer la notification de statut à %s : "
                "les messages privés sont inaccessibles (%s).",
                recipient.id,
                description,
            )
            return False
        except discord.HTTPException:
            logger.exception(
                "Échec de l'envoi de la notification de statut à %s (%s).",
                recipient.id,
                description,
            )
            return False
        return True

    member_notified = await send_dm(member, member_message, "membre")
    if member.id == DEVELOPER_USER_ID:
        return member_notified, member_notified

    developer = bot.get_user(DEVELOPER_USER_ID)
    if developer is None:
        try:
            developer = await bot.fetch_user(DEVELOPER_USER_ID)
        except discord.NotFound:
            logger.error(
                "Le compte développeur configuré (%s) est introuvable.",
                DEVELOPER_USER_ID,
            )
            return member_notified, False
        except discord.HTTPException:
            logger.exception(
                "Impossible de récupérer le compte développeur configuré (%s).",
                DEVELOPER_USER_ID,
            )
            return member_notified, False

    developer_notified = await send_dm(
        developer,
        developer_message,
        "développeur",
    )
    return member_notified, developer_notified


async def send_character_deletion_notification(
    interaction: discord.Interaction,
    member: discord.Member,
    character_name: str,
    reason: str,
) -> str | None:
    if interaction.guild_id is None:
        return " La notification de suppression n'a pas été envoyée : serveur introuvable."

    with database_connection() as connection:
        configured_channel = connection.execute(
            """
            SELECT channel_id FROM character_deletion_channels
            WHERE guild_id = ?
            """,
            (interaction.guild_id,),
        ).fetchone()
    if configured_channel is None:
        return (
            " La fiche est archivée, mais aucune notification n'a été envoyée. "
            "Configure un salon avec `/configurer_salon_suppressions`."
        )

    try:
        channel = bot.get_channel(configured_channel["channel_id"])
        if channel is None:
            channel = await bot.fetch_channel(configured_channel["channel_id"])
    except discord.NotFound:
        logger.exception(
            "Le salon de notifications de suppression %s est introuvable.",
            configured_channel["channel_id"],
        )
        return " La fiche est archivée, mais le salon de notification configuré est introuvable."
    except discord.Forbidden:
        logger.exception(
            "Accès refusé au salon de notifications de suppression %s.",
            configured_channel["channel_id"],
        )
        return " La fiche est archivée, mais le salon de notification est inaccessible."
    except discord.HTTPException:
        logger.exception(
            "Impossible de récupérer le salon de notifications de suppression %s.",
            configured_channel["channel_id"],
        )
        return " La fiche est archivée, mais le salon de notification n'a pas pu être récupéré."

    if not isinstance(channel, discord.TextChannel) or channel.guild.id != interaction.guild_id:
        logger.error(
            "Le salon de notification de suppression %s n'est pas un salon texte "
            "valide du serveur %s.",
            configured_channel["channel_id"],
            interaction.guild_id,
        )
        return " La fiche est archivée, mais le salon de notification configuré est invalide."

    try:
        await channel.send(
            f"🗃️ **Fiche de personnage archivée**\n"
            f"Personnage : **{character_name}**\n"
            f"Membre : {member.mention}\n"
            f"Archivée par : {interaction.user.mention}\n"
            f"Raison : {reason}",
            allowed_mentions=discord.AllowedMentions(
                users=[member, interaction.user],
            ),
        )
    except discord.Forbidden:
        logger.exception(
            "Permission insuffisante pour publier la notification d'archivage "
            "dans le salon %s.",
            channel.id,
        )
        return " La fiche est archivée, mais je n'ai pas la permission d'écrire dans le salon de notification."
    except discord.HTTPException:
        logger.exception(
            "Échec de l'envoi de la notification d'archivage dans le salon %s.",
            channel.id,
        )
        return " La fiche est archivée, mais Discord n'a pas accepté la notification."
    return None


async def publish_profile_to_channel(
    interaction: discord.Interaction,
    channel_id: int,
    character_name: str,
    profile_data: Mapping[str, object],
    owner: discord.Member | discord.User,
    status: str,
    validated_by: discord.Member | discord.User | None = None,
    validated_at: str | None = None,
    remarks: str | None = None,
    extra_message_ids: list[int] | None = None,
) -> tuple[int, int, str]:
    destination = bot.get_channel(channel_id)
    if destination is None:
        destination = await bot.fetch_channel(channel_id)
    if not isinstance(destination, (discord.TextChannel, discord.ForumChannel)):
        raise ValueError("Le salon configuré n'est ni un salon texte ni un forum.")
    if destination.guild.id != interaction.guild_id:
        raise ValueError("Le salon configuré appartient à un autre serveur.")

    habitant_role = find_habitant_role(interaction.guild) if status == "active" else None
    contents = profile_publication_contents(
        character_name,
        profile_data,
        owner,
        status,
        validated_by,
        validated_at,
        remarks,
        str(profile_data.get("concept", "")),
        str(profile_data.get("personality", "")),
        str(profile_data.get("story", "")),
        habitant_role,
    )
    allowed_mentions = discord.AllowedMentions(
        users=[owner],
        roles=[habitant_role] if habitant_role is not None else [],
    )
    if isinstance(destination, discord.ForumChannel):
        applied_tags = []
        if status in FORUM_STATUS_TAGS:
            status_tag = find_forum_status_tag(destination, status)
            if status_tag is None:
                raise ValueError(
                    f"Le forum {destination.name} doit posséder le tag "
                    f"« {FORUM_STATUS_TAGS[status]} »."
                )
            applied_tags.append(status_tag)
        created = await destination.create_thread(
            name=character_name[:100],
            content=contents[0],
            allowed_mentions=allowed_mentions,
            applied_tags=applied_tags,
        )
        publish_target = created.thread
        first_message = created.message
    else:
        publish_target = destination
        first_message = await destination.send(
            content=contents[0],
            allowed_mentions=allowed_mentions,
        )

    posted_message_ids = []
    for content in contents[1:]:
        message = await publish_target.send(
            content=content,
            allowed_mentions=discord.AllowedMentions.none(),
        )
        posted_message_ids.append(message.id)
    if extra_message_ids is not None:
        extra_message_ids.extend(posted_message_ids)
    return publish_target.id, first_message.id, destination.mention


async def edit_profile_publication(
    interaction: discord.Interaction,
    channel_id: int,
    message_id: int,
    extra_message_ids: list[int],
    character_name: str,
    profile_data: Mapping[str, object],
    owner: discord.Member | discord.User,
    validated_by: discord.Member | discord.User,
    validated_at: str,
    remarks: str | None,
    concept: str,
    personality: str,
    backstory: str,
) -> tuple[int, int, str, list[int]]:
    target = bot.get_channel(channel_id)
    if target is None:
        target = await bot.fetch_channel(channel_id)
    if not isinstance(target, (discord.TextChannel, discord.Thread)):
        raise ValueError("La publication existante n'est ni un salon texte ni un fil.")
    if target.guild.id != interaction.guild_id:
        raise ValueError("La publication existante appartient à un autre serveur.")
    if isinstance(target, discord.Thread):
        if not await set_forum_thread_status_tag(target, "active"):
            raise ValueError(
                "Impossible d'appliquer le tag « validé » au forum. Vérifie que "
                "le tag existe et que le bot peut modifier les tags du post."
            )
        await target.edit(name=character_name[:100])

    habitant_role = find_habitant_role(interaction.guild) if interaction.guild else None
    contents = profile_publication_contents(
        character_name,
        profile_data,
        owner,
        "active",
        validated_by,
        validated_at,
        remarks,
        concept,
        personality,
        backstory,
        habitant_role,
    )
    first_message = await target.fetch_message(message_id)
    await first_message.edit(
        content=contents[0],
        allowed_mentions=discord.AllowedMentions(
            users=[owner],
            roles=[habitant_role] if habitant_role is not None else [],
        ),
    )

    updated_extra_message_ids = []
    for index, content in enumerate(contents[1:]):
        if index < len(extra_message_ids):
            try:
                message = await target.fetch_message(extra_message_ids[index])
            except discord.NotFound:
                message = await target.send(
                    content=content,
                    allowed_mentions=discord.AllowedMentions.none(),
                )
            else:
                await message.edit(
                    content=content,
                    allowed_mentions=discord.AllowedMentions.none(),
                )
        else:
            message = await target.send(
                content=content,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        updated_extra_message_ids.append(message.id)

    for message_id_to_remove in extra_message_ids[len(contents) - 1 :]:
        try:
            message_to_remove = await target.fetch_message(message_id_to_remove)
        except discord.NotFound:
            continue
        await message_to_remove.delete()

    return target.id, first_message.id, target.mention, updated_extra_message_ids


async def find_profile_continuation_message_ids(
    channel_id: int,
    message_id: int,
    character_name: str,
    profile_data: dict[str, object],
    concept: str,
    personality: str,
    backstory: str,
) -> list[int]:
    expected_contents = profile_content_chunks(
        character_name,
        profile_data,
        concept,
        personality,
        backstory,
    )[1:]
    if not expected_contents or bot.user is None:
        return []

    target = bot.get_channel(channel_id)
    if target is None:
        target = await bot.fetch_channel(channel_id)
    if not isinstance(target, (discord.TextChannel, discord.Thread)):
        raise ValueError("La publication existante n'est ni un salon texte ni un fil.")
    first_message = await target.fetch_message(message_id)

    found_message_ids = []
    expected_index = 0
    async for message in target.history(
        limit=100,
        after=first_message,
        oldest_first=True,
    ):
        if (
            message.author.id == bot.user.id
            and message.content == expected_contents[expected_index]
        ):
            found_message_ids.append(message.id)
            expected_index += 1
            if expected_index == len(expected_contents):
                break
    return found_message_ids


async def save_and_send_for_review(
    interaction: discord.Interaction,
    answers: dict[str, str],
) -> None:
    if interaction.guild_id is None:
        await interaction.followup.send(
            "La fiche doit être créée depuis un serveur.",
            ephemeral=True,
        )
        return

    identity = answers["identity"]
    surname = extract_profile_field(identity, "Nom")
    first_name = extract_profile_field(identity, "Prénom")
    character_name = " ".join(part for part in (first_name, surname) if part)
    if not character_name:
        character_name = interaction.user.display_name
    character_name = character_name[:80]

    profile_data = dict(answers)
    profile_data["uploaded_images"] = []
    profile_json = json.dumps(profile_data, ensure_ascii=False)
    concept = (
        extract_profile_field(answers["daily_life"], "Métier / Études")
        or extract_profile_field(identity, "Race")
    )
    with database_connection() as connection:
        if not reserve(connection, interaction.guild_id, interaction.user.id):
            connection.rollback()
            await interaction.followup.send("Tu as déjà une fiche. Utilise /fiche modifier.", ephemeral=True)
            return
        connection.execute(
            """
            INSERT INTO characters (
                guild_id, user_id, name, concept, personality, backstory,
                status, profile_data, publication_channel_id, publication_message_id,
                review_channel_id, review_message_id, validated_by, validated_at,
                staff_notes
            )
            VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, NULL, NULL, NULL, NULL, NULL, NULL, NULL)

            """,
            (
                interaction.guild_id,
                interaction.user.id,
                character_name,
                concept,
                answers["personality"],
                answers["story"],
                profile_json,
            ),
        )
        persona = connection.execute("SELECT persona FROM characters WHERE guild_id=? AND user_id=?",
                                     (interaction.guild_id,interaction.user.id)).fetchone()[0]
        review_channel = connection.execute(
            "SELECT channel_id FROM fiche_review_channels WHERE guild_id = ?",
            (interaction.guild_id,),
        ).fetchone()

    guild_name = (
        interaction.guild.name
        if interaction.guild is not None
        else str(interaction.guild_id)
    )
    await notify_status_change(
        interaction.user,
        interaction.user,
        guild_name,
        character_name,
        "pending",
        None,
    )

    if review_channel is None:
        response_text = (
            "Ta fiche est enregistrée en attente, mais le staff n'a pas encore "
            "configuré son salon de réception."
        )
        await interaction.followup.send(response_text, ephemeral=True)
        return

    try:
        review_channel_id, review_message_id, channel_mention = (
            await publish_profile_to_channel(
                interaction,
                review_channel["channel_id"],
                character_name,
                profile_data,
                interaction.user,
                "pending",
                None,
                None,
                None,
                None,
            )
        )
    except ValueError:
        logger.exception(
            "Le salon de réception des fiches configuré pour le serveur %s est invalide.",
            interaction.guild_id,
        )
        await interaction.followup.send(
            "Ta fiche est enregistrée, mais le salon de réception configuré n'est "
            "plus valide. Demande au staff de le reconfigurer.",
            ephemeral=True,
        )
        return
    except discord.HTTPException:
        logger.exception(
            "Impossible d'envoyer la fiche de %s au salon de réception %s.",
            interaction.user.id,
            review_channel["channel_id"],
        )
        await interaction.followup.send(
            "Ta fiche est enregistrée, mais je n'ai pas pu l'envoyer au staff. "
            "Demande-lui de vérifier le salon et mes permissions.",
            ephemeral=True,
        )
        return

    with database_connection() as connection:
        connection.execute(
            """
            UPDATE characters
            SET review_channel_id = ?, review_message_id = ?
            WHERE guild_id = ? AND user_id = ? AND persona = ?
            """,
            (
                review_channel_id,
                review_message_id,
                interaction.guild_id,
                interaction.user.id, persona,
            ),
        )

    response_text = (
        f"Ta fiche a été envoyée au staff dans {channel_mention}. "
        "Elle sera publiée dans le salon des fiches après validation."
    )
    await interaction.followup.send(response_text, ephemeral=True)


async def save_edited_profile_for_review(
    interaction: discord.Interaction,
    character: sqlite3.Row,
    profile_data: dict[str, object],
) -> None:
    if interaction.guild_id is None:
        await interaction.followup.send(
            "La fiche doit être modifiée depuis un serveur.",
            ephemeral=True,
        )
        return

    identity = profile_data.get("identity", "")
    daily_life = profile_data.get("daily_life", "")
    character_name = character["name"]
    if isinstance(identity, str):
        surname = extract_profile_field(identity, "Nom")
        first_name = extract_profile_field(identity, "Prénom")
        new_name = " ".join(part for part in (first_name, surname) if part)
        if new_name:
            character_name = new_name[:80]
    concept = character["concept"]
    if isinstance(daily_life, str):
        concept = (
            extract_profile_field(daily_life, "Métier / Études")
            or (
                extract_profile_field(identity, "Race")
                if isinstance(identity, str)
                else ""
            )
            or concept
        )
    personality = profile_data.get("personality", character["personality"])
    backstory = profile_data.get("story", character["backstory"])
    if not isinstance(personality, str):
        personality = character["personality"]
    if not isinstance(backstory, str):
        backstory = character["backstory"]

    try:
        extra_message_ids = json.loads(character["publication_extra_message_ids"])
    except json.JSONDecodeError:
        logger.exception(
            "Les références des parties de la publication de %s ne sont pas un JSON valide.",
            interaction.user.id,
        )
        extra_message_ids = []
    if not isinstance(extra_message_ids, list) or not all(
        isinstance(message_id, int) for message_id in extra_message_ids
    ):
        logger.error(
            "Les références des parties de la publication de %s sont invalides.",
            interaction.user.id,
        )
        extra_message_ids = []

    continuation_recovery_warning = ""
    if (
        not extra_message_ids
        and character["publication_channel_id"]
        and character["publication_message_id"]
    ):
        try:
            previous_profile_data = json.loads(character["profile_data"])
            if isinstance(previous_profile_data, dict):
                extra_message_ids = await find_profile_continuation_message_ids(
                    character["publication_channel_id"],
                    character["publication_message_id"],
                    character["name"],
                    previous_profile_data,
                    character["concept"],
                    character["personality"],
                    character["backstory"],
                )
        except (json.JSONDecodeError, discord.HTTPException, ValueError):
            logger.exception(
                "Impossible de retrouver les messages supplémentaires de la "
                "publication existante pour le membre %s.",
                interaction.user.id,
            )
            continuation_recovery_warning = (
                " Je n'ai pas pu retrouver les anciennes parties de la publication ; "
                "vérifie-les après la revalidation."
            )

    previous_review_post = (
        character["review_channel_id"],
        character["review_message_id"],
    )
    with database_connection() as connection:
        review_channel = connection.execute(
            "SELECT channel_id FROM fiche_review_channels WHERE guild_id = ?",
            (interaction.guild_id,),
        ).fetchone()
        connection.execute(
            """
            UPDATE characters
            SET name = ?, concept = ?, personality = ?, backstory = ?,
                status = 'pending', profile_data = ?,
                publication_extra_message_ids = ?,
                review_channel_id = NULL, review_message_id = NULL,
                validated_by = NULL, validated_at = NULL, staff_notes = NULL
            WHERE guild_id = ? AND user_id = ? AND persona = ?
            """,
            (
                character_name,
                concept,
                personality,
                backstory,
                json.dumps(profile_data, ensure_ascii=False),
                json.dumps(extra_message_ids),
                interaction.guild_id,
                interaction.user.id, character["persona"],
            ),
        )

    if character["status"] != "pending":
        guild_name = (
            interaction.guild.name
            if interaction.guild is not None
            else str(interaction.guild_id)
        )
        await notify_status_change(
            interaction.user,
            interaction.user,
            guild_name,
            character_name,
            "pending",
            None,
        )

    previous_posts_updated = True
    if character["publication_channel_id"] and character["publication_message_id"]:
        updated = await update_profile_status_message(
            character["publication_channel_id"],
            character["publication_message_id"],
            "pending",
            None,
            None,
            "Fiche modifiée — en attente de validation.",
        )
        previous_posts_updated = previous_posts_updated and updated
    if previous_review_post[0] and previous_review_post[1]:
        updated = await update_profile_status_message(
            previous_review_post[0],
            previous_review_post[1],
            "archived",
            None,
            None,
            "Remplacée par une fiche modifiée en attente de validation.",
        )
        previous_posts_updated = previous_posts_updated and updated

    if review_channel is None:
        response_text = (
            "La partie choisie a été modifiée et ta fiche est maintenant en attente. "
            "Le staff doit configurer un salon de réception avant de pouvoir la "
            "vérifier."
        )
        if not previous_posts_updated:
            response_text += " Une ancienne publication n'a pas pu être actualisée."
        response_text += continuation_recovery_warning
        await interaction.followup.send(response_text, ephemeral=True)
        return

    try:
        review_channel_id, review_message_id, channel_mention = (
            await publish_profile_to_channel(
                interaction,
                review_channel["channel_id"],
                character_name,
                profile_data,
                interaction.user,
                "pending",
                None,
                None,
                None,
                None,
            )
        )
    except ValueError:
        logger.exception(
            "Le salon de réception des fiches configuré pour le serveur %s est invalide.",
            interaction.guild_id,
        )
        await interaction.followup.send(
            "La modification est enregistrée et la fiche reste en attente, mais le "
            "salon de réception est invalide. Demande au staff de le reconfigurer.",
            ephemeral=True,
        )
        return
    except discord.HTTPException:
        logger.exception(
            "Impossible d'envoyer la fiche modifiée de %s au salon de réception %s.",
            interaction.user.id,
            review_channel["channel_id"],
        )
        await interaction.followup.send(
            "La modification est enregistrée et la fiche reste en attente, mais je "
            "n'ai pas pu l'envoyer au staff. Demande-lui de vérifier le salon et mes "
            "permissions.",
            ephemeral=True,
        )
        return

    try:
        with database_connection() as connection:
            connection.execute(
                """
                UPDATE characters
                SET review_channel_id = ?, review_message_id = ?
                WHERE guild_id = ? AND user_id = ? AND persona = ?
                """,
                (
                    review_channel_id,
                    review_message_id,
                    interaction.guild_id,
                    interaction.user.id, character["persona"],
                ),
            )
    except sqlite3.Error:
        logger.exception(
            "La fiche modifiée de %s a été envoyée, mais sa référence n'a pas pu "
            "être enregistrée.",
            interaction.user.id,
        )
        await interaction.followup.send(
            "La fiche modifiée a été envoyée au staff, mais je n'ai pas pu enregistrer "
            "son message. Contacte l'administrateur du bot.",
            ephemeral=True,
        )
        return

    response_text = (
        f"La partie choisie a été modifiée. Ta fiche est en attente de validation "
        f"par le staff dans {channel_mention}."
    )
    if not previous_posts_updated:
        response_text += " Une ancienne publication n'a pas pu être actualisée."
    response_text += continuation_recovery_warning
    await interaction.followup.send(response_text, ephemeral=True)


class RealControls:
    async def interaction_check(self, interaction):
        if current_lab((interaction.guild_id, interaction.user.id)):
            await test_reply(interaction, "Contrôle réel bloqué. Utilise /test desactiver pour revenir au jeu.")
            return False
        return True


class CharacterProfileModal(RealControls, discord.ui.Modal):
    def __init__(self, page_index: int = 0, answers: dict[str, str] | None = None):
        page_key, page_title, page_template = PROFILE_PAGES[page_index]
        super().__init__(title=f"Fiche ({page_index + 1}/{len(PROFILE_PAGES)}) - {page_title}")
        self.page_index = page_index
        self.page_key = page_key
        self.answers = dict(answers or {})
        self.section = discord.ui.TextInput(
            label=f"Complète la rubrique : {page_title}",
            style=discord.TextStyle.paragraph,
            default=page_template,
            max_length=4000,
        )
        self.add_item(self.section)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None:
            await interaction.response.send_message(
                "La fiche doit être créée depuis un serveur.",
                ephemeral=True,
            )
            return

        self.answers[self.page_key] = self.section.value.strip()
        next_page = self.page_index + 1
        if next_page < len(PROFILE_PAGES):
            _, next_title, _ = PROFILE_PAGES[next_page]
            await interaction.response.send_message(
                f"Rubrique « {PROFILE_PAGES[self.page_index][1]} » enregistrée. "
                f"Clique sur le bouton pour continuer avec « {next_title} ».",
                view=CharacterWizardView(next_page, self.answers),
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        await save_and_send_for_review(interaction, self.answers)


class CharacterWizardView(RealControls, discord.ui.View):
    def __init__(self, page_index: int, answers: dict[str, str]):
        super().__init__(timeout=900)
        self.page_index = page_index
        self.answers = dict(answers)

    @discord.ui.button(label="Continuer", style=discord.ButtonStyle.primary)
    async def continue_form(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await interaction.response.send_modal(
            CharacterProfileModal(self.page_index, self.answers)
        )


class CharacterEditModal(RealControls, discord.ui.Modal):
    def __init__(
        self,
        section_key: str,
        section_title: str,
        current_content: str,
        owner_id: int,
        persona: str,
    ):
        super().__init__(title=f"Modifier : {section_title}")
        self.persona = persona
        self.section_key = section_key
        self.owner_id = owner_id
        self.section = discord.ui.TextInput(
            label=f"Nouvelle rubrique : {section_title}",
            style=discord.TextStyle.paragraph,
            default=current_content,
            max_length=4000,
        )
        self.add_item(self.section)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None:
            await interaction.response.send_message(
                "La fiche doit être modifiée depuis un serveur.",
                ephemeral=True,
            )
            return
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                "Seule la personne ayant lancé la commande peut modifier cette fiche.",
                ephemeral=True,
            )
            return

        with database_connection() as connection:
            character = connection.execute(
                """
                SELECT * FROM characters
                WHERE guild_id = ? AND user_id = ?
                """,
                (interaction.guild_id, interaction.user.id),
            ).fetchone()

        if character is None or character["persona"] != self.persona:
            await interaction.response.send_message(
                "Ta fiche n'existe plus. Utilise `/fiche creer` pour en créer une.",
                ephemeral=True,
            )
            return
        if character["status"] in ("archived","dead","deceased"):
            await interaction.response.send_message(
                "Ta fiche est archivée ; elle ne peut pas être modifiée.",
                ephemeral=True,
            )
            return

        try:
            profile_data = json.loads(character["profile_data"])
        except json.JSONDecodeError:
            logger.exception(
                "Les données de la fiche de %s ne sont pas un JSON valide.",
                interaction.user.id,
            )
            await interaction.response.send_message(
                "Je ne peux pas lire ta fiche. Demande au staff de vérifier les "
                "données avant de réessayer.",
                ephemeral=True,
            )
            return
        if not isinstance(profile_data, dict):
            await interaction.response.send_message(
                "Je ne peux pas lire ta fiche. Demande au staff de vérifier les "
                "données avant de réessayer.",
                ephemeral=True,
            )
            return

        profile_data[self.section_key] = self.section.value.strip()
        await interaction.response.defer(ephemeral=True, thinking=True)
        await save_edited_profile_for_review(
            interaction,
            character,
            profile_data,
        )


class CharacterEditSectionSelect(discord.ui.Select):
    def __init__(self, owner_id: int):
        self.owner_id = owner_id
        options = [
            discord.SelectOption(label=title, value=key)
            for key, title, _ in PROFILE_PAGES
        ]
        super().__init__(
            placeholder="Choisis la partie à modifier",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                "Seule la personne ayant lancé la commande peut modifier cette fiche.",
                ephemeral=True,
            )
            return
        if interaction.guild_id is None:
            await interaction.response.send_message(
                "La fiche doit être modifiée depuis un serveur.",
                ephemeral=True,
            )
            return

        section_key = self.values[0]
        section = next(
            (page for page in PROFILE_PAGES if page[0] == section_key),
            None,
        )
        if section is None:
            await interaction.response.send_message(
                "Cette partie de la fiche n'est pas valide. Relance la commande.",
                ephemeral=True,
            )
            return

        with database_connection() as connection:
            character = connection.execute(
                """
                SELECT persona, status, profile_data
                FROM characters
                WHERE guild_id = ? AND user_id = ?
                """,
                (interaction.guild_id, interaction.user.id),
            ).fetchone()
        if character is None:
            await interaction.response.send_message(
                "Ta fiche n'existe plus. Utilise `/fiche creer` pour en créer une.",
                ephemeral=True,
            )
            return
        if character["status"] in ("archived","dead","deceased"):
            await interaction.response.send_message(
                "Ta fiche est archivée ; elle ne peut pas être modifiée.",
                ephemeral=True,
            )
            return

        try:
            profile_data = json.loads(character["profile_data"])
        except json.JSONDecodeError:
            logger.exception(
                "Les données de la fiche de %s ne sont pas un JSON valide.",
                interaction.user.id,
            )
            await interaction.response.send_message(
                "Je ne peux pas lire ta fiche. Demande au staff de vérifier les "
                "données avant de réessayer.",
                ephemeral=True,
            )
            return
        current_content = (
            profile_data.get(section_key, section[2])
            if isinstance(profile_data, dict)
            else section[2]
        )
        if not isinstance(current_content, str):
            current_content = section[2]
        await interaction.response.send_modal(
            CharacterEditModal(
                section_key,
                section[1],
                current_content,
                self.owner_id,
                character["persona"],
            )
        )


class CharacterEditView(RealControls, discord.ui.View):
    def __init__(self, owner_id: int):
        super().__init__(timeout=300)
        self.add_item(CharacterEditSectionSelect(owner_id))


class CharacterCommands(app_commands.Group):
    def __init__(self) -> None:
        super().__init__(name="fiche", description="Gérer sa fiche personnage")

    @app_commands.command(name="archives",description="Relire tes anciennes fiches")
    async def archives(self, interaction: discord.Interaction):
        with database_connection() as db:
            rows = db.execute("""SELECT * FROM archives WHERE guild_id=?1 AND user_id=?2
                UNION ALL SELECT * FROM characters WHERE guild_id=?1 AND user_id=?2 AND status='archived'""",
                (interaction.guild_id,interaction.user.id)).fetchall()
        if not rows:
            return await reply(interaction,"Aucune archive.")
        data = "\n\n".join(r["name"]+"\n"+(profile_document(json.loads(r["profile_data"])) or r["backstory"])
                           for r in rows)
        await reply(interaction,"Archives",file=discord.File(io.BytesIO(data.encode()),filename="archives.txt"))


    @app_commands.command(name="creer", description="Créer ta fiche")
    async def create(self, interaction: discord.Interaction) -> None:
        with database_connection() as db:
            exists = db.execute("SELECT 1 FROM characters WHERE guild_id=? AND user_id=? AND status!='archived'",
                                (interaction.guild_id,interaction.user.id)).fetchone()
        if exists:
            await reply(interaction,"Tu as déjà une fiche. Utilise /fiche modifier.")
            return
        await interaction.response.send_modal(CharacterProfileModal())

    @app_commands.command(
        name="modifier",
        description="Modifier une seule partie de ta fiche personnage",
    )
    @app_commands.guild_only()
    async def edit(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None:
            await interaction.response.send_message(
                "Les fiches ne peuvent être modifiées que dans un serveur.",
                ephemeral=True,
            )
            return

        with database_connection() as connection:
            character = connection.execute(
                """
                SELECT status FROM characters
                WHERE guild_id = ? AND user_id = ?
                """,
                (interaction.guild_id, interaction.user.id),
            ).fetchone()
        if character is None:
            await interaction.response.send_message(
                "Tu n'as pas encore de fiche. Utilise `/fiche creer`.",
                ephemeral=True,
            )
            return
        if character["status"] in ("archived","dead","deceased"):
            await interaction.response.send_message(
                "Ta fiche est archivée ; elle ne peut pas être modifiée.",
                ephemeral=True,
            )
            return

        await interaction.response.send_message(
            "Choisis la partie de ta fiche que tu souhaites modifier. "
            "La modification repassera en attente de validation par le staff.",
            view=CharacterEditView(interaction.user.id),
            ephemeral=True,
        )

    @app_commands.command(name="voir", description="Consulter ta fiche personnage")
    async def view(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None:
            await interaction.response.send_message(
                "Les fiches ne sont consultables que dans un serveur.",
                ephemeral=True,
            )
            return

        with database_connection() as connection:
            character = connection.execute(
                """
                SELECT *
                FROM characters
                WHERE guild_id = ? AND user_id = ?
                """,
                (interaction.guild_id, interaction.user.id),
            ).fetchone()

        if character is None:
            await interaction.response.send_message(
                "Tu n'as pas encore de fiche. Utilise `/fiche creer`.",
                ephemeral=True,
            )
            return

        profile_data = json.loads(character["profile_data"])
        if profile_data:
            profile_text = profile_document(profile_data)
            validated_by = (
                f"<@{character['validated_by']}>"
                if character["validated_by"]
                else "—"
            )
            profile_text += (
                "\n\n## 🛡️ Validation du staff\n"
                f"**Statut :** {CHARACTER_STATUS_LABELS[character['status']]}\n"
                f"**Validé par :** {validated_by}\n"
                f"**Date de validation :** "
                f"{discord_timestamp(character['validated_at'])}\n"
                f"**Remarques :** {character['staff_notes'] or '—'}"
            )
            file = discord.File(
                io.BytesIO(profile_text.encode("utf-8")),
                filename="fiche-personnage.txt",
            )
            await interaction.response.send_message(
                content=(
                    f"Statut de ta fiche : "
                    f"{CHARACTER_STATUS_LABELS[character['status']]}"
                ),
                file=file,
                ephemeral=True,
            )
            return

        await interaction.response.send_message(
            embed=build_character_embed(
                character["name"],
                character["concept"],
                character["personality"],
                character["backstory"],
                character["status"],
            ),
            ephemeral=True,
        )

    async def _set_status(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
        status: str,
        remarks: str | None = None,
    ) -> None:
        if interaction.guild_id is None:
            await interaction.response.send_message(
                "Cette commande doit être utilisée dans un serveur.",
                ephemeral=True,
            )
            return

        staff_notes = (
            remarks.replace("\r", " ").replace("\n", " ").strip()[:500]
            if remarks and remarks.strip()
            else None
        )
        with database_connection() as connection:
            character = connection.execute(
                """
                SELECT * FROM characters
                WHERE guild_id = ? AND user_id = ?
                """,
                (interaction.guild_id, member.id),
            ).fetchone()

        if character is None:
            await interaction.response.send_message(
                f"{member.display_name} n'a pas de fiche dans ce serveur.",
                ephemeral=True,
            )
            return
        if character["status"] in ("archived","dead","deceased"):
            return await reply(interaction,"Fiche en lecture seule.")


        if status == "active":
            if character["status"] == "active" and character["publication_message_id"]:
                await interaction.response.send_message(
                    f"La fiche de {member.display_name} est déjà validée.",
                    ephemeral=True,
                )
                return

            has_existing_publication = bool(
                character["publication_channel_id"]
                and character["publication_message_id"]
            )
            configured_channel = None
            if not has_existing_publication:
                with database_connection() as connection:
                    configured_channel = connection.execute(
                        "SELECT channel_id FROM fiche_channels WHERE guild_id = ?",
                        (interaction.guild_id,),
                    ).fetchone()
                if configured_channel is None:
                    await interaction.response.send_message(
                        "Configure d'abord le salon de publication avec "
                        "`/configurer_salon_fiches`.",
                        ephemeral=True,
                    )
                    return

            try:
                extra_message_ids = json.loads(
                    character["publication_extra_message_ids"]
                )
            except json.JSONDecodeError:
                logger.exception(
                    "Les références des parties de la publication de %s "
                    "ne sont pas un JSON valide.",
                    member.id,
                )
                extra_message_ids = []
            if not isinstance(extra_message_ids, list) or not all(
                isinstance(message_id, int) for message_id in extra_message_ids
            ):
                logger.error(
                    "Les références des parties de la publication de %s sont invalides.",
                    member.id,
                )
                extra_message_ids = []

            profile_data = json.loads(character["profile_data"])
            if not profile_data:
                profile_data = {
                    "concept": character["concept"],
                    "personality": character["personality"],
                    "backstory": character["backstory"],
                }
            validated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            await interaction.response.defer(ephemeral=True, thinking=True)
            try:
                if has_existing_publication:
                    (
                        publication_channel_id,
                        publication_message_id,
                        channel_mention,
                        extra_message_ids,
                    ) = await edit_profile_publication(
                        interaction,
                        character["publication_channel_id"],
                        character["publication_message_id"],
                        extra_message_ids,
                        character["name"],
                        profile_data,
                        member,
                        interaction.user,
                        validated_at,
                        staff_notes,
                        character["concept"],
                        character["personality"],
                        character["backstory"],
                    )
                else:
                    extra_message_ids = []
                    (
                        publication_channel_id,
                        publication_message_id,
                        channel_mention,
                    ) = await publish_profile_to_channel(
                        interaction,
                        configured_channel["channel_id"],
                        character["name"],
                        profile_data,
                        member,
                        "active",
                        interaction.user,
                        validated_at,
                        staff_notes,
                        extra_message_ids=extra_message_ids,
                    )
            except ValueError as error:
                logger.exception(
                    "Impossible de trouver une publication valide pour "
                    "la fiche de %s sur le serveur %s.",
                    member.id,
                    interaction.guild_id,
                )
                await interaction.followup.send(
                    f"La fiche n'a pas été validée : {error}",
                    ephemeral=True,
                )
                return
            except discord.HTTPException:
                logger.exception(
                    "Impossible de publier ou de modifier la fiche validée de %s.",
                    member.id,
                )
                await interaction.followup.send(
                    "La fiche reste en attente : je n'ai pas pu publier ou modifier "
                    "sa publication. Vérifie mes permissions et réessaie.",
                    ephemeral=True,
                )
                return

            try:
                with database_connection() as connection:
                    changed = connection.execute(
                        """
                        UPDATE characters
                        SET status = 'active', validated_by = ?, validated_at = ?,
                            staff_notes = ?, publication_channel_id = ?,
                            publication_message_id = ?,
                            publication_extra_message_ids = ?
                        WHERE guild_id = ? AND user_id = ? AND persona = ? AND profile_data = ? AND status = ?
                        """,
                        (
                            interaction.user.id,
                            validated_at,
                            staff_notes,
                            publication_channel_id,
                            publication_message_id,
                            json.dumps(extra_message_ids),
                            interaction.guild_id,
                            member.id, character["persona"], character["profile_data"], character["status"],
                        ),
                    )
                    if not changed.rowcount:
                        raise sqlite3.IntegrityError("Fiche modifiée pendant la validation")
                    connection.execute("INSERT INTO journal(g,token,actor,detail) VALUES(?,lower(hex(randomblob(16))),?,?)",
                                       (str(interaction.guild_id),str(interaction.user.id),"Validation "+character["persona"]))
            except sqlite3.Error:
                logger.exception(
                    "La fiche de %s a été publiée, mais son statut n'a pas pu "
                    "être enregistré.",
                    member.id,
                )
                await update_profile_status_message(
                    publication_channel_id,
                    publication_message_id,
                    "pending",
                    None,
                    None,
                    None,
                )
                await interaction.followup.send(
                    "La fiche a été publiée, mais son statut n'a pas pu être "
                    "enregistré. Contacte l'administrateur du bot.",
                    ephemeral=True,
                )
                return

            if character["status"] != status:
                guild_name = (
                    interaction.guild.name
                    if interaction.guild is not None
                    else str(interaction.guild_id)
                )
                await notify_status_change(
                    member,
                    interaction.user,
                    guild_name,
                    character["name"],
                    status,
                    staff_notes,
                    validated_at,
                )

            review_updated = True
            if character["review_channel_id"] and character["review_message_id"]:
                review_updated = await update_profile_status_message(
                    character["review_channel_id"],
                    character["review_message_id"],
                    "active",
                    interaction.user.id,
                    validated_at,
                    staff_notes,
                )
            assigned_roles, missing_role_fields, role_errors = (
                await assign_profile_roles(member, profile_data)
            )
            visitor_role_warning = await remove_visitor_role(member)
            nickname_warning = await update_member_nickname(member, profile_data)
            announcement_warning = ""
            if not has_existing_publication:
                with database_connection() as connection:
                    announcement_channel = connection.execute(
                        """
                        SELECT channel_id FROM character_announcement_channels
                        WHERE guild_id = ?
                        """,
                        (interaction.guild_id,),
                    ).fetchone()
            else:
                announcement_channel = None

            if announcement_channel is not None:
                try:
                    target = bot.get_channel(announcement_channel["channel_id"])
                    if target is None:
                        target = await bot.fetch_channel(
                            announcement_channel["channel_id"]
                        )
                    if (
                        not isinstance(target, discord.TextChannel)
                        or target.guild.id != interaction.guild_id
                    ):
                        logger.error(
                            "Le salon d'annonce configuré pour le serveur %s "
                            "n'est plus un salon texte valide de ce serveur.",
                            interaction.guild_id,
                        )
                        announcement_warning = (
                            " L'annonce n'a pas pu être publiée : le salon "
                            "configuré est invalide."
                        )
                    else:
                        profile_url = discord_message_url(
                            interaction.guild_id,
                            publication_channel_id,
                            publication_message_id,
                        )
                        await target.send(
                            f"✨ Nouveau personnage ! {member.mention} joue "
                            f"désormais **{character['name']}**.\n"
                            f"[Voir sa fiche]({profile_url})",
                            allowed_mentions=discord.AllowedMentions(users=[member]),
                        )
                except discord.HTTPException:
                    logger.exception(
                        "Impossible d'annoncer le personnage %s du membre %s "
                        "dans le salon configuré.",
                        character["name"],
                        member.id,
                    )
                    announcement_warning = (
                        " La fiche est validée, mais l'annonce n'a pas pu être "
                        "publiée. Vérifie les permissions du salon."
                    )

            response_text = (
                f"La fiche de {member.display_name} est validée et "
                f"{'mise à jour' if has_existing_publication else 'publiée'} dans "
                f"{channel_mention}."
            )
            if assigned_roles:
                response_text += (
                    " Rôles attribués ou déjà présents : "
                    + ", ".join(assigned_roles)
                    + "."
                )
            if missing_role_fields:
                response_text += (
                    " Aucun rôle déterminé pour les champs : "
                    + ", ".join(missing_role_fields)
                    + "."
                )
            if role_errors:
                response_text += " " + " ".join(role_errors)
            if visitor_role_warning:
                response_text += visitor_role_warning
            if nickname_warning:
                response_text += nickname_warning
            response_text += announcement_warning
            if not review_updated:
                response_text += (
                    " Le message de réception ou son tag de forum « validé » "
                    "n'a pas pu être actualisé."
                )
            await interaction.followup.send(response_text, ephemeral=True)
            return

        with database_connection() as connection:
            game = Game(connection, interaction.guild_id)
            game.audit(interaction.user.id, f"{status} {character['persona']} {staff_notes or ''}")
            connection.execute(
                """
                UPDATE characters
                SET status = ?, validated_by = NULL, validated_at = NULL,
                    staff_notes = ?
                WHERE guild_id = ? AND user_id = ? AND persona = ?
                """,
                (status, staff_notes, interaction.guild_id, member.id,character["persona"]),
            )

        if character["status"] != status:
            guild_name = (
                interaction.guild.name
                if interaction.guild is not None
                else str(interaction.guild_id)
            )
            await notify_status_change(
                member,
                interaction.user,
                guild_name,
                character["name"],
                status,
                staff_notes,
            )

        await interaction.response.defer(ephemeral=True, thinking=True)
        publication_updated = True
        for channel_id, message_id in (
            (character["review_channel_id"], character["review_message_id"]),
            (character["publication_channel_id"], character["publication_message_id"]),
        ):
            if channel_id and message_id:
                updated = await update_profile_status_message(
                    channel_id,
                    message_id,
                    status,
                    None,
                    None,
                    staff_notes,
                )
                publication_updated = publication_updated and updated

        deletion_notification_warning = ""
        if status == "archived":
            notification_warning = await send_character_deletion_notification(
                interaction,
                member,
                character["name"],
                staff_notes or "Raison non précisée",
            )
            if notification_warning:
                deletion_notification_warning = notification_warning

        message = (
            f"Statut de la fiche de {member.display_name} : "
            f"{CHARACTER_STATUS_LABELS[status]}."
        )
        if not publication_updated:
            message += (
                " Le statut est enregistré, mais une publication ou son tag de "
                "forum n'a pas pu être actualisé. Vérifie notamment que le forum "
                "possède le tag correspondant au statut."
            )
        message += deletion_notification_warning
        await interaction.followup.send(
            message,
            ephemeral=True,
        )

    @app_commands.command(name="valider", description="Valider la fiche d'un membre")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.describe(remarks="Remarques visibles dans la fiche")
    async def approve(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
        remarks: str | None = None,
    ) -> None:
        await self._set_status(interaction, member, "active", remarks)

    @app_commands.command(
        name="a_modifier",
        description="Demander des modifications sur la fiche d'un membre",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.describe(remarks="Remarques visibles dans la fiche")
    async def request_changes(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
        remarks: str | None = None,
    ) -> None:
        await self._set_status(interaction, member, "revision", remarks)

    @app_commands.command(name="refuser", description="Refuser la fiche d'un membre")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.describe(remarks="Remarques visibles dans la fiche")
    async def reject(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
        remarks: str | None = None,
    ) -> None:
        await self._set_status(interaction, member, "rejected", remarks)

    @app_commands.command(
        name="supprimer",
        description="Archiver la fiche d'un membre sans l'effacer définitivement",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.describe(reason="Raison obligatoire de l'archivage")
    async def archive(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
        reason: str,
    ) -> None:
        if not reason.strip():
            await interaction.response.send_message(
                "La raison de l'archivage est obligatoire.",
                ephemeral=True,
            )
            return
        if interaction.guild_id is None:
            await interaction.response.send_message(
                "Cette commande doit être utilisée dans un serveur.",
                ephemeral=True,
            )
            return
        with database_connection() as connection:
            notification_channel = connection.execute(
                """
                SELECT channel_id FROM character_deletion_channels
                WHERE guild_id = ?
                """,
                (interaction.guild_id,),
            ).fetchone()
        if notification_channel is None:
            await interaction.response.send_message(
                "Configure d'abord un salon de notification avec "
                "`/configurer_salon_suppressions` pour archiver une fiche.",
                ephemeral=True,
            )
            return
        await self._set_status(interaction, member, "archived", reason)

    @app_commands.command(
        name="ajouter_image",
        description="Ajouter une image à ta fiche personnage",
    )
    @app_commands.guild_only()
    @app_commands.describe(image="Image de référence à joindre à ta fiche")
    async def add_image(
        self,
        interaction: discord.Interaction,
        image: discord.Attachment,
    ) -> None:
        if interaction.guild_id is None:
            await interaction.response.send_message(
                "Cette commande doit être utilisée dans un serveur.",
                ephemeral=True,
            )
            return

        image_extensions = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif"}
        has_image_type = (
            image.content_type is not None and image.content_type.startswith("image/")
        )
        has_image_extension = Path(image.filename).suffix.casefold() in image_extensions
        if not has_image_type and not has_image_extension:
            await interaction.response.send_message(
                "Le fichier fourni doit être une image.",
                ephemeral=True,
            )
            return

        with database_connection() as connection:
            character = connection.execute(
                """
                SELECT persona, status, profile_data, publication_channel_id,
                    publication_message_id, review_channel_id, review_message_id
                FROM characters
                WHERE guild_id = ? AND user_id = ?
                """,
                (interaction.guild_id, interaction.user.id),
            ).fetchone()

        if character is None:
            await interaction.response.send_message(
                "Crée d'abord ta fiche avec `/fiche creer`.",
                ephemeral=True,
            )
            return
        if character["status"] in ("archived","dead","deceased"):
            await interaction.response.send_message(
                "Ta fiche est archivée ; tu ne peux plus y ajouter d'image.",
                ephemeral=True,
            )
            return
        if character["status"] == "active":
            target_channel_id = character["publication_channel_id"]
            target_message_id = character["publication_message_id"]
        else:
            target_channel_id = character["review_channel_id"]
            target_message_id = character["review_message_id"]
        if not target_channel_id or not target_message_id:
            await interaction.response.send_message(
                "Aucun message de réception ou de publication n'est associé à ta "
                "fiche. Demande au staff de vérifier le salon configuré.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            target = bot.get_channel(target_channel_id)
            if target is None:
                target = await bot.fetch_channel(target_channel_id)
            if not isinstance(target, (discord.TextChannel, discord.Thread)):
                await interaction.followup.send(
                    "Le salon de publication associé à ta fiche n'est plus valide. "
                    "Demande au staff de vérifier la configuration.",
                    ephemeral=True,
                )
                return

            if target.guild.id != interaction.guild_id:
                await interaction.followup.send(
                    "Le salon de publication associé à ta fiche appartient à un "
                    "autre serveur. Demande au staff de vérifier la configuration.",
                    ephemeral=True,
                )
                return

            reference = target.get_partial_message(
                target_message_id
            )
            posted_image = await target.send(
                file=await image.to_file(),
                reference=reference,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.HTTPException:
            logger.exception(
                "Impossible d'ajouter une image à la fiche de l'utilisateur %s.",
                interaction.user.id,
            )
            await interaction.followup.send(
                "Je n'ai pas pu joindre cette image à ta fiche. Vérifie mes "
                "permissions et réessaie.",
                ephemeral=True,
            )
            return

        profile_missing = False
        try:
            with database_connection() as connection:
                connection.execute("BEGIN IMMEDIATE")
                current_profile = connection.execute(
                    """
                    SELECT profile_data FROM characters
                    WHERE guild_id = ? AND user_id = ? AND persona=?
                    """,
                    (interaction.guild_id, interaction.user.id,character["persona"]),
                ).fetchone()
                if current_profile is None:
                    profile_missing = True
                else:
                    profile_data = json.loads(current_profile["profile_data"])
                    uploaded_images = profile_data.setdefault("uploaded_images", [])
                    if not isinstance(uploaded_images, list):
                        uploaded_images = []
                        profile_data["uploaded_images"] = uploaded_images
                    if posted_image.attachments:
                        uploaded_images.append(posted_image.attachments[0].url)
                    connection.execute(
                        """
                        UPDATE characters SET profile_data = ?
                        WHERE guild_id = ? AND user_id = ?
                        """,
                        (
                            json.dumps(profile_data, ensure_ascii=False),
                            interaction.guild_id,
                            interaction.user.id,
                        ),
                    )
        except sqlite3.Error:
            logger.exception(
                "Impossible d'enregistrer l'image jointe à la fiche de %s.",
                interaction.user.id,
            )
            await interaction.followup.send(
                "L'image a été publiée, mais son lien n'a pas pu être enregistré "
                "dans ta fiche.",
                ephemeral=True,
            )
            return

        if profile_missing:
            await interaction.followup.send(
                "L'image a été publiée, mais la fiche a changé pendant "
                "l'opération. Demande au staff de vérifier son état.",
                ephemeral=True,
            )
            return
        await interaction.followup.send(
            "L'image a été ajoutée à ta fiche.",
            ephemeral=True,
        )


class SingleServerCommandTree(app_commands.CommandTree):
    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if (interaction.data or {}).get("name") == "test":
            try:
                owner_key(interaction)
                return True
            except Refus as exc:
                if getattr(interaction,"type",None)==discord.InteractionType.autocomplete:
                    await interaction.response.autocomplete([])
                    return False
                await test_reply(interaction, str(exc))
                return False
        if interaction.guild_id == AUTHORIZED_GUILD_ID:
            if (interaction.data or {}).get("name") == "help":
                return True
            if current_lab((interaction.guild_id, interaction.user.id)):
                await test_reply(interaction, "Commande réelle bloquée. Utilise /test ou /test desactiver.")
                return False
            return True

        try:
            await interaction.response.send_message(
                "Ce bot est réservé à son serveur RP.",
                ephemeral=True,
            )
        except discord.HTTPException:
            logger.exception(
                "Impossible d'informer l'utilisateur %s que le bot est réservé "
                "au serveur %s.",
                interaction.user.id,
                AUTHORIZED_GUILD_ID,
            )
        return False


class RoleplayBot(commands.Bot):
    async def setup_hook(self) -> None:
        initialize_database()
        self.tree.add_command(CharacterCommands())
        guild = discord.Object(id=AUTHORIZED_GUILD_ID)
        self.tree.copy_global_to(guild=guild)
        self.tree.clear_commands(guild=None)
        await self.tree.sync(guild=guild)


intents = discord.Intents.default()
bot = RoleplayBot(
    command_prefix="!",
    intents=intents,
    tree_cls=SingleServerCommandTree,
)
PREVIEW = {
    "serveur": "1582222402958659646",
    "lieux": {
        "Cimetière": "1582992904018985021", "Forêt interdite": "1582992938256965632",
        "Temple des divinités": "1582992945383219220", "Banque": "1582992953528557688",
        "Tribunal": "1582992960365006969", "Dimension des âmes": "1582992967407370320",
        "Souterrains": "1582992974634024980", "Arène": "1582992983412703333"},
    "ressources": {"carte": "1582993008352301168", "calendrier": "1582993030997348432",
                    "missions": "1582993037242671114", "registre": "1582993023325966356"}
}


class Refus(Exception):
    pass


def require(ok, message="Paramètres incompatibles avec cette opération."):
    if not ok:
        raise Refus(message)


FORUMS = {
    "kuronet": "1583476160107643011", "ville": "1583476541050847264",
    "civique": "1583476888394006557", "mysteres": "1583476975920488578",
    "destins": "1583477067926864032", "vivante": "1583477142581411971",
    "hrp": "1583477296000667668",
}
ModuleName = Literal["kuronet","ville","civique","mysteres","destins","vivante","hrp"]


def migrate_extensions(db):
    for sql in (
        """CREATE TABLE IF NOT EXISTS payment_requests(
            g TEXT,ref TEXT,environment TEXT,owner TEXT,sender TEXT,target TEXT,
            amount INTEGER,expires REAL,deadline REAL,state TEXT,PRIMARY KEY(g,ref))""",
        """CREATE TABLE IF NOT EXISTS ext_flags(g TEXT, module TEXT, enabled INTEGER,
           delegate TEXT, PRIMARY KEY(g,module))""",
        """CREATE TABLE IF NOT EXISTS kn_profiles(g TEXT,p TEXT,alias TEXT,bio TEXT,image TEXT,
           notify INTEGER DEFAULT 0, approved INTEGER DEFAULT 0, PRIMARY KEY(g,p), UNIQUE(g,alias))""",
        """CREATE TABLE IF NOT EXISTS kn_edges(g TEXT,p TEXT,target TEXT,kind TEXT,
           PRIMARY KEY(g,p,target,kind))""",
        """CREATE TABLE IF NOT EXISTS kn_posts(id INTEGER PRIMARY KEY, g TEXT,p TEXT,uid TEXT,
           alias TEXT, body TEXT, words TEXT, tag TEXT, photo TEXT, alt TEXT, parent INTEGER,
           state TEXT, stamp INTEGER, token TEXT, thread TEXT,message TEXT, original INTEGER,
           reviewer TEXT, UNIQUE(g,token), UNIQUE(g,message))""",
        """CREATE TABLE IF NOT EXISTS kn_flags(g TEXT,id INTEGER,p TEXT,reason TEXT,
           PRIMARY KEY(g,id,p))""",
        """CREATE TABLE IF NOT EXISTS kn_hits(g TEXT,id INTEGER,uid TEXT,emoji TEXT,stamp INTEGER,
           PRIMARY KEY(g,id,uid,emoji))""",
        """CREATE TABLE IF NOT EXISTS ext_items(id INTEGER PRIMARY KEY,g TEXT,module TEXT,
           kind TEXT,p TEXT,title TEXT,data TEXT,state TEXT,stamp INTEGER,expires INTEGER,
           token TEXT, UNIQUE(g,token))""",
        """CREATE TABLE IF NOT EXISTS ext_actions(g TEXT,id INTEGER,p TEXT,kind TEXT,
           value TEXT,stamp INTEGER,PRIMARY KEY(g,id,p,kind))""",
        """CREATE TABLE IF NOT EXISTS ext_diary(g TEXT,p TEXT,id INTEGER PRIMARY KEY,body TEXT)""",
        """CREATE TABLE IF NOT EXISTS ext_orders(g TEXT,token TEXT,id INTEGER,p TEXT,seller TEXT,
           qty INTEGER,total INTEGER,state TEXT,stamp INTEGER,PRIMARY KEY(g,token))""",
        "CREATE INDEX IF NOT EXISTS kn_feed ON kn_posts(g,state,stamp)",
        "CREATE INDEX IF NOT EXISTS ext_catalog ON ext_items(g,module,kind,state)",
    ):
        db.execute(sql)


def duration(seconds):
    import math
    hours, r = divmod(max(0, math.ceil(seconds)), 3600)
    return f"{hours:02} h {r//60:02} min {r%60:02} s"


def migrate(db):
    duplicates = db.execute("""SELECT guild_id,user_id,count(*) FROM characters
        WHERE status!='archived' GROUP BY guild_id,user_id HAVING count(*)>1""").fetchall()
    if duplicates:
        raise RuntimeError(f"Staff — doublons à examiner {list(map(tuple, duplicates))}")
    if "persona" not in [r[1] for r in db.execute("PRAGMA table_info(characters)")]:
        db.execute("ALTER TABLE characters ADD COLUMN persona TEXT")
    db.execute("UPDATE characters SET persona=lower(hex(randomblob(16))) WHERE persona IS NULL")
    for sql in (
        """CREATE UNIQUE INDEX IF NOT EXISTS unique_live ON characters(guild_id,user_id)
            WHERE status!='archived'""",
        """CREATE TRIGGER IF NOT EXISTS identify AFTER INSERT ON characters WHEN NEW.persona IS NULL
            BEGIN UPDATE characters SET persona=lower(hex(randomblob(16))) WHERE rowid=NEW.rowid; END""",
        "CREATE TABLE IF NOT EXISTS archives AS SELECT * FROM characters WHERE 0",
        """CREATE TRIGGER IF NOT EXISTS frozen BEFORE UPDATE ON characters
            WHEN OLD.status IN ('archived','dead','deceased') AND OLD.persona IS NOT NULL
            BEGIN SELECT raise(ABORT,'Fiche en lecture seule'); END""",
        """CREATE TABLE IF NOT EXISTS players(g TEXT,p TEXT, number INTEGER PRIMARY KEY AUTOINCREMENT,
            place TEXT, version INTEGER DEFAULT 0, money INTEGER DEFAULT 0 CHECK(money>=0),
            worked INTEGER DEFAULT 0, consent INTEGER DEFAULT 0, sent INTEGER DEFAULT 0, UNIQUE(g,p))""",
        "CREATE TABLE IF NOT EXISTS settings(g TEXT,k TEXT,v TEXT,PRIMARY KEY(g,k))",
        "CREATE TABLE IF NOT EXISTS blocks(g TEXT,p TEXT,target TEXT,PRIMARY KEY(g,p,target))",
        """CREATE TABLE IF NOT EXISTS journal(g TEXT,token TEXT,actor TEXT,detail TEXT,
            stamp TEXT DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(g,token))""",
        """CREATE TABLE IF NOT EXISTS missions(g TEXT,p TEXT,q TEXT,team TEXT,step INTEGER,state TEXT,
            PRIMARY KEY(g,p,q))""",
        """CREATE TRIGGER IF NOT EXISTS close_missions AFTER UPDATE OF status ON characters
            WHEN NEW.status IN ('archived','dead','deceased') BEGIN
            UPDATE missions SET state='archivée' WHERE g=NEW.guild_id AND p=NEW.persona AND state='en cours';
            END""",
    ):
        db.execute(sql)
    migrate_extensions(db)


def copy_database(source, destination, upgrade=False):
    """Copie hors ligne vers une base vide, avec migration facultative."""
    require(not Path(destination).exists())
    with database_connection(source) as src, database_connection(destination) as dst:
        src.backup(dst)
        if upgrade:
            dst.execute("BEGIN IMMEDIATE")
            migrate(dst)


def reserve(db, guild, user):
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    ids = guild, user
    if db.execute("SELECT 1 FROM characters WHERE guild_id=? AND user_id=? AND status!='archived'", ids).fetchone():
        return False
    db.execute("INSERT INTO archives SELECT * FROM characters WHERE guild_id=? AND user_id=?", ids)
    db.execute("DELETE FROM characters WHERE guild_id=? AND user_id=? AND status='archived'", ids)
    return True


QUESTS = {
    "cle": ("La clé sans numéro", ("Trouver la clé", "Identifier la porte"), 4, None, 0),
    "chemin": ("Le chemin qui manque", ("Relever les traces", "Tracer la carte"), 3, "cle", 30),
    "rubans": ("Trois rubans", ("Réunir les trois rubans", "Les rapporter au temple"), 6, None, 0),
}


class Game:
    def __init__(self, db, guild):
        self.db = db
        self.g = str(guild)

    def run(self, sql, *args):
        return self.db.execute(sql, (self.g, *args))

    def lock(self):
        if not self.db.in_transaction:
            self.db.execute("BEGIN IMMEDIATE")

    def get(self, key, default=None):
        row = self.run("SELECT v FROM settings WHERE g=? AND k=?", key).fetchone()
        if row:
            return json.loads(row[0])
        if self.g == PREVIEW["serveur"]:
            return PREVIEW["ressources"].get(key, default)
        return default

    def audit(self, actor, detail, token=None):
        require(self.run("INSERT OR IGNORE INTO journal(g,token,actor,detail) VALUES(?,?,?,?)",
                         str(token or secrets.token_hex(16)), str(actor), detail).rowcount,
                "Action déjà traitée.")

    def set(self, actor, key, value):
        self.audit(actor, f"{key} {self.get(key)} → {value}")
        self.run("INSERT OR REPLACE INTO settings VALUES(?,?,?)", key, json.dumps(value))

    def player(self, user):
        self.lock()
        c = self.run("""SELECT persona,name,profile_data,user_id FROM characters
            WHERE guild_id=? AND user_id=? AND status='active'""", user).fetchone()
        if not c:
            status=self.run("SELECT status FROM characters WHERE guild_id=? AND user_id=?",user).fetchone()
            require(status,"Aucune fiche pour ce personnage.")
            if status[0] in ("dead","deceased"):
                raise Refus("Ce personnage est décédé. Sa fiche est en lecture seule.")
            require(status[0]!="archived","Personnage archivé. Fiche en lecture seule.")
            raise Refus("La fiche de ce personnage doit être validée.")
        p = c["persona"]
        row = self.run("SELECT * FROM players WHERE g=? AND p=?", p).fetchone()
        if not row:
            self.run("INSERT INTO players(g,p) VALUES(?,?)", p)
            row = self.run("SELECT * FROM players WHERE g=? AND p=?", p).fetchone()
        return dict(row) | dict(c)

    def active(self, p):
        require(self.run("SELECT 1 FROM characters WHERE guild_id=? AND persona=? AND status='active'", p).fetchone(),
                "Personnage indisponible.")

    def move(self, a, dest, token):
        self.lock()
        self.active(a["p"])
        require(a["place"] != dest, "Déjà sur place.")
        require(self.run("""UPDATE players SET place=?2,version=version+1
            WHERE g=?1 AND p=?3 AND version=?4""", dest, a["p"], a["version"]).rowcount,
            "Position modifiée. Consulte /localisation.")
        self.audit(a["p"], f"Déplacement {dest}", token)

    def credit(self, p, amount):
        self.lock()
        self.active(p)
        require(type(amount) is int and self.run("""UPDATE players SET money=money+?2
            WHERE g=?1 AND p=?3 AND money+?2 BETWEEN 0 AND 9000000000000000""", amount, p).rowcount,
            "Solde insuffisant ou plafond atteint.")

    def pay(self, a, b, amount, token, reason):
        require(a != b and type(amount) is int and 0 < amount <= 1000000000,
                "Choisis un autre personnage et un montant entier positif.")
        self.lock()
        self.active(b)
        self.db.execute("SAVEPOINT paiement")
        try:
            self.audit(a, f"Paiement {amount} vers {b} {reason}", token)
            self.credit(a, -amount)
            self.credit(b, amount)
        except (Refus, sqlite3.Error):
            self.db.execute("ROLLBACK TO paiement")
            raise
        finally:
            self.db.execute("RELEASE paiement")

    def now(self):
        return time.time()

    def sms(self, a, b):
        require(a["p"]!=b["p"],"Tu ne peux pas t’envoyer un SMS.")
        require(a["consent"] and b["consent"],"Les deux personnages doivent consentir aux SMS.")
        require(not self.run(
            "SELECT 1 FROM blocks WHERE g=?1 AND ((p=?2 AND target=?3) OR (p=?3 AND target=?2))",
            a["p"], b["p"]).fetchone(), "SMS indisponible.")
        require(self.run("UPDATE players SET sent=?2 WHERE g=?1 AND p=?3 AND sent<=?2-30",
                         int(self.now()), a["p"]).rowcount, "Attends 30 secondes entre deux SMS.")

    def quest(self, p, q, action, team, actor):
        self.lock()
        self.active(p)
        title, goals, limit, prior, reward = QUESTS[q]
        def find(key):
            return self.run("SELECT * FROM missions WHERE g=? AND p=? AND q=?", p, key).fetchone()
        row = find(q)
        if action == "accepter":
            require(not row, "Mission déjà prise ou terminée.")
            require(not prior or (find(prior) and find(prior)["state"] == "validée"), "Prérequis incomplet.")
            require(self.run("SELECT count(*) FROM missions WHERE g=? AND q=? AND state='en cours'", q).fetchone()[0] < limit,
                    "Mission complète.")
            self.run("INSERT INTO missions VALUES(?,?,?,?,0,'en cours')", p, q, team)
        else:
            require(row and row["state"] == "en cours", "Mission inactive ou déjà validée.")
            if action == "abandonner":
                self.run("DELETE FROM missions WHERE g=? AND p=? AND q=?", p, q)
            elif action == "progresser":
                require(row["step"] < len(goals), "Validation du responsable attendue.")
                self.run("UPDATE missions SET step=step+1 WHERE g=? AND p=? AND q=?", p, q)
            else:
                require(action == "valider" and row["step"] == len(goals), "Objectifs incomplets.")
                self.run("UPDATE missions SET state='validée' WHERE g=? AND p=? AND q=?", p, q)
                if reward:
                    self.credit(p, reward)
        self.audit(actor, f"{action} {title} {p}")

async def reply(i, text, **kwargs):
    if isinstance(kwargs.get("view"),ConfirmationView) and not i.response.is_done():
        kwargs["view"].origin=i
    send = i.followup.send if i.response.is_done() else i.response.send_message
    await send(text[:2000], ephemeral=True, allowed_mentions=discord.AllowedMentions.none(), **kwargs)


def protected(channel):
    return re.search("hrp|hors.rp|fiche|inventaire|téléphone|telephone|ressource|annonce|calendrier|registre|tableau.des.missions",
                     channel.name.casefold())


def excluded(game, cid):
    if str(cid) in FORUMS.values():
        return True
    if any(game.get(k) == cid for k in PREVIEW["ressources"]):
        return True
    return any(game.run(f"SELECT 1 FROM {table} WHERE guild_id=? AND channel_id=?", cid).fetchone()
               for table in ("fiche_channels", "fiche_review_channels", "character_announcement_channels",
                             "character_deletion_channels"))


def tracks_position(guild_id, channel):
    """Sur KUROBIKA, seuls les huit lieux et leurs fils participent aux déplacements."""
    base = channel.parent if isinstance(channel, discord.Thread) else channel
    return bool(base and str(guild_id) == PREVIEW["serveur"]
                and str(base.id) in PREVIEW["lieux"].values())


def location(game, channel):
    if not channel or protected(channel) or excluded(game, str(channel.id)):
        return None
    base = channel.parent if isinstance(channel, discord.Thread) else channel
    if not base or (base != channel and (protected(base) or excluded(game, str(base.id)))):
        return None
    if game.run("SELECT 1 FROM rp_channels WHERE guild_id=? AND channel_id=?", base.id).fetchone():
        return base


def accessible(game, channel, member):
    base = location(game, channel)
    if not base or str(channel.guild.id) != game.g or member.guild.id != channel.guild.id:
        return False
    perms = channel.permissions_for(member)
    thread = isinstance(channel, discord.Thread)
    if not perms.view_channel or not (perms.send_messages_in_threads if thread else perms.send_messages):
        return False
    if thread and (channel.archived or channel.locked or
                   (channel.is_private() and not channel.get_member(member.id) and not perms.manage_threads)):
        return False
    owned = {str(r.id) for r in member.roles}
    category = getattr(base, "category_id", None)
    group = game.get(f"roles:{category}", []) if category else []
    if group and owned.isdisjoint(group):
        return False
    roles = game.get(f"roles:{base.id}", [])
    if "palais" in (base.name + getattr(getattr(base, "category", None), "name", "")).casefold() and not roles:
        roles = [str(v) for k,v in configure_role_ids().items()
                 if any(word in k.casefold() for word in ("palais", "impér", "royale"))]
    return not roles or not owned.isdisjoint(roles)


def guard(game, channel, member):
    require(accessible(game, channel, member), "Lieu indisponible ou accès refusé.")
    a = game.player(member.id)
    if game.g != PREVIEW["serveur"] or tracks_position(game.g, channel):
        verify_place(a, str(channel.id))
    return a


def verify_place(a, place, command="/deplacer"):
    require(a["place"] == place, f"Tu es ailleurs. Utilise {command} pour rejoindre ce lieu.")


async def moderate(factory, message):
    if not tracks_position(message.guild.id, message.channel):
        return
    with factory() as db:
        game = Game(db, message.guild.id)
        mode = game.get("moderation", "avertir")
        if mode == "off" or not location(game, message.channel):
            return
        try:
            guard(game, message.channel, message.author)
            return
        except Refus as exc:
            warning = str(exc)
    if mode == "supprimer" and message.channel.permissions_for(message.guild.me).manage_messages:
        try:
            await message.delete()
        except discord.HTTPException:
            logger.warning("Suppression impossible %s", message.id)
    try:
        await message.author.send(warning)
    except discord.HTTPException:
        logger.info("Avertissement privé impossible %s", message.id)


@contextmanager
def session(i):
    require(i.guild_id, "Commande réservée au serveur.")
    with database_connection() as db:
        yield Game(db, i.guild_id)


def visible_place(game, i, a):
    channel = i.guild.get_channel_or_thread(int(a["place"])) if a["place"] else None
    return channel if tracks_position(game.g, channel) and accessible(game, channel, i.user) else None


@bot.tree.command()
async def localisation(interaction: discord.Interaction):
    """Voir la position de ton personnage."""
    i = interaction
    with session(i) as game:
        a = game.player(i.user.id)
        channel = visible_place(game, i, a)
    await reply(i, channel.mention if channel else "Lieu absent ou inaccessible. Utilise /deplacer.")


@bot.tree.command()
async def deplacer(interaction: discord.Interaction, destination: discord.TextChannel | discord.Thread):
    """Rejoindre un des huit lieux de KUROBIKA ou un de leurs fils."""
    require(tracks_position(interaction.guild_id, destination),
            "Ce salon ne fait pas partie des huit lieux de déplacement.")
    i = interaction
    with session(i) as game:
        a = game.player(i.user.id)
    await i.response.defer(ephemeral=True)
    with session(i) as game:
        dest = i.guild.get_channel_or_thread(destination.id)
        require(accessible(game, dest, i.user), "Lieu indisponible ou accès refusé.")
        old = visible_place(game, i, a)
        game.move(a, str(dest.id), i.id)
    failures = 0
    for channel, verb in ((old, "quitte les lieux"), (dest, "arrive")):
        if channel:
            try:
                await channel.send(f"{discord.utils.escape_markdown(a['name'])} {verb}.",
                                   allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException:
                failures += 1
    await reply(i, "Déplacement enregistré." + (f" Annonces non livrées — {failures}." if failures else ""))


@bot.tree.command()
async def argent(interaction: discord.Interaction):
    """Consulter ton solde fictif."""
    with session(interaction) as game:
        a = game.player(interaction.user.id)
    await reply(interaction, f"{a['money']} pièces fictives.")


BOOT_ID = secrets.token_hex(16)
DONE = "Cette opération a déjà été traitée."
STALE = "Cette confirmation appartient à une ancienne session et n’est plus valide."
SWITCHED = "Le personnage actuellement sélectionné ne correspond plus à cette demande."
EXPIRED = "Cette confirmation a expiré. Merci de recommencer l’opération."
PAY_EXPIRED = "Cette demande de paiement a expiré. Aucun montant n’a été transféré."


def incident(exc):
    # Aucun argument d’exception, chemin, requête SQL ou contenu d’interaction.
    import traceback
    ref = secrets.token_hex(5)
    frames = [(f.name,f.lineno) for f in traceback.extract_tb(exc.__traceback__) if f.filename==__file__]
    logger.error("Incident %s · %s · %s",ref,type(exc).__name__,frames[-6:])
    return f"Erreur interne · référence {ref}. Merci de transmettre cette référence au staff."


class ConfirmationView(discord.ui.View):
    origin=None

    def disable(self):
        for child in self.children:
            child.disabled=True
        self.stop()

    async def on_timeout(self):
        if self.done:
            return
        self.done=True
        self.disable()
        text=PAY_EXPIRED if isinstance(self,PaymentDecision) else EXPIRED
        lab=getattr(self,"lab",None)
        if lab:
            if current_lab(lab.key) is not lab:
                return
            metric(lab,"confirmation",time.perf_counter(),"expiré")
            text=TEST_LABEL+"\n"+text
        if self.origin:
            try:
                await self.origin.edit_original_response(content=text,view=self,
                                                        allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException:
                pass  # Message éphémère disparu, la date métier reste contraignante.


async def finish_view(view, i, result, lab=None):
    if view.done:
        view.disable()
        if getattr(i,"message",None) and not i.response.is_done():
            try:
                return await i.response.edit_message(
                    content=(TEST_LABEL+"\n" if lab else "")+result,
                    view=view, allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException:
                pass
    await (test_reply if lab else reply)(i,result)


def payment_ttl(game):
    value=game.get("expiration_paiement",60)
    return value if type(value) is int and 1<=value<=900 else 60


def payment_context(g):
    return g.epoch if isinstance(g,Sandbox) else "production-"+BOOT_ID


def prepare_payment(g, owner, sender, target, amount, ref):
    require(type(amount) is int and 0<amount<=1000000000,"Montant entier attendu entre 1 et 1 000 000 000.")
    require(sender["p"]!=target["p"],"Tu ne peux pas te payer toi-même.")
    require(sender["money"]>=amount,"Solde insuffisant.")
    ttl=payment_ttl(g)
    require(g.run("""INSERT OR IGNORE INTO payment_requests
        (g,ref,environment,owner,sender,target,amount,expires,deadline,state)
        VALUES(?,?,?,?,?,?,?,?,?,'attente')""",str(ref),payment_context(g),str(owner),
        sender["p"],target["p"],amount,g.now()+ttl,time.monotonic()+ttl).rowcount,DONE)
    return ttl


def decide_payment(g, owner, ref, expected, accept, reason=""):
    """À appeler dans une transaction. Le contrôle final et les deux écritures partagent le verrou."""
    g.lock()
    row=g.run("SELECT * FROM payment_requests WHERE g=? AND ref=?",str(ref)).fetchone()
    require(row and row["environment"]==payment_context(g),STALE)
    require(row["owner"]==str(owner),"Cette demande appartient à un autre utilisateur.")
    require(row["state"]=="attente",PAY_EXPIRED if row["state"]=="expiré" else DONE)
    sender,target,amount=expected
    require((row["sender"],row["target"],row["amount"])==expected,"Demande de paiement incohérente.")
    if isinstance(g,Sandbox):
        require(g.key==(int(g.g),owner),STALE)
        selected=g.selected
    else:
        selected=owner
    if g.now()>=row["expires"] or time.monotonic()>=row["deadline"]:
        state,result="expiré",PAY_EXPIRED
    elif not accept:
        state,result="annulé","Paiement annulé."
    else:
        require(g.player(selected)["p"]==sender,SWITCHED)
        g.active(target)
        require(g.now()<row["expires"] and time.monotonic()<row["deadline"],PAY_EXPIRED)
        g.pay(sender,target,amount,"paiement-"+str(ref),reason)
        state="confirmé"
        result="Paiement fictif confirmé." if isinstance(g,Sandbox) else "Paiement enregistré."
    require(g.run("""UPDATE payment_requests SET state=?2 WHERE g=?1 AND ref=?3
                     AND state='attente'""",state,str(ref)).rowcount,DONE)
    return result


class PaymentDecision(ConfirmationView):
    def __init__(self,game,owner,sender,target,amount,ref,reason=""):
        super().__init__(timeout=prepare_payment(game,owner,sender,target,amount,ref))
        self.lab=game if isinstance(game,Sandbox) else None
        self.owner,self.guild,self.ref=owner,int(game.g),ref
        self.target_id=target["user_id"]
        self.expected=(sender["p"],target["p"],amount)
        self.reason=reason
        self.done=False

    async def finish(self,i,accept):
        start=time.perf_counter()
        lab=self.lab
        success=False
        try:
            require((i.guild_id,i.user.id)==(self.guild,self.owner),"Cette demande appartient à un autre utilisateur.")
            require(not self.done,DONE)
            if lab:
                require(current_lab(owner_key(i)) is lab,STALE)
                lab.touch()
                with lab.db:
                    result=decide_payment(lab,self.owner,self.ref,self.expected,accept)
            else:
                require(not current_lab((i.guild_id,i.user.id)),STALE)
                require(i.permissions.use_application_commands,"Permission d’utiliser les commandes requise.")
                if accept:
                    await i.guild.fetch_member(self.target_id)
                require(not current_lab((i.guild_id,i.user.id)),STALE)
                with session(i) as g:
                    result=decide_payment(g,self.owner,self.ref,self.expected,accept,self.reason)
            success=True
            self.done=True
        except Refus as exc:
            result=str(exc)
            if result==PAY_EXPIRED:
                self.done=True
        except discord.HTTPException:
            result="Impossible de vérifier le destinataire. Aucun transfert."
        except Exception as exc:
            result=incident(exc)
        if lab:
            button_metric(lab,"paiement",start,result,success)
        await finish_view(self,i,result,lab)

    @discord.ui.button(label="Confirmer",style=discord.ButtonStyle.success)
    async def confirm(self,i,button):
        await self.finish(i,True)

    @discord.ui.button(label="Annuler")
    async def cancel(self,i,button):
        await self.finish(i,False)


@bot.tree.command()
async def payer(interaction: discord.Interaction, destinataire: discord.Member,
                montant: app_commands.Range[int, 1, 1000000000], motif: str = ""):
    """Confirmer un transfert de pièces fictives."""
    i = interaction
    require(i.user.id != destinataire.id and type(montant) is int and montant > 0, "Paiement invalide.")
    with session(i) as game:
        a, b = game.player(i.user.id), game.player(destinataire.id)
        require(a["money"] >= montant, "Solde insuffisant.")

        view=PaymentDecision(game,i.user.id,a,b,montant,i.id,motif)

    await reply(i, f"Envoyer {montant} pièces à {b['name']} (<@{destinataire.id}>) ? {motif}",
                view=view)


@bot.tree.command()
async def travail(interaction: discord.Interaction, activite: str = ""):
    """Exercer un métier validé avec un délai partagé."""
    with session(interaction) as game:
        a = game.player(interaction.user.id)
        result = work_result(game, a, activite)
    await reply(interaction, result)


def work_result(game, a, activite):
    field = extract_profile_field(json.loads(a["profile_data"]).get("daily_life", ""), "Métier / Études")
    jobs = game.get("emplois", {})
    options = [j.strip() for j in re.split(r"[,;/+]| et ", field.casefold()) if j.strip() in jobs]
    require(options, "Aucun métier rémunéré configuré pour ta fiche.")
    job = activite.casefold() or (options[0] if len(options) == 1 else "")
    require(job in options, "Choisis une activité parmi " + ", ".join(options))
    now = int(game.now())
    remaining = a["worked"] + game.get("delai", 3600) - now
    require(remaining <= 0, f"Attends encore {duration(remaining)}.")
    game.credit(a["p"], jobs[job])
    game.run("UPDATE players SET worked=?2 WHERE g=?1 AND p=?3", now, a["p"])
    game.audit(a["p"], f"{job} +{jobs[job]}")
    return f"{jobs[job]} pièces gagnées."


def clock(game):
    real, rp = game.get("origine", [0, 0])
    return rp + (game.now() - real) * game.get("rythme", 1)


def zone(name):
    if name == "UTC":
        return timezone.utc
    try:
        return ZoneInfo(name)
    except (ValueError, KeyError, TypeError):
        raise Refus("Fuseau indisponible. Vérifie tzdata ou utilise UTC.")


@bot.tree.command()
async def meteo(interaction: discord.Interaction):
    """Consulter le calendrier et la météo RP commune."""
    with session(interaction) as game:
        game.player(interaction.user.id)
        date = datetime.fromtimestamp(clock(game), zone(game.get("fuseau", "UTC")))
        season = ("hiver", "printemps", "été", "automne")[date.month % 12 // 3]
        weather = game.get("meteo", "Ciel dégagé")
    await reply(interaction, f"{date:%d/%m/%Y %H:%M} · {season} · {weather}")


@bot.tree.command()
async def telephone(interaction: discord.Interaction,
                    action: Literal["numero","activer","desactiver","bloquer","debloquer","sms"]="numero",
                    numero: int = 0, texte: str = ""):
    """Gérer ton téléphone fictif et envoyer un SMS privé."""
    i = interaction
    with session(i) as game:
        a = game.player(i.user.id)
        result = f"N° RP {a['number']} · SMS " + ("activés" if a["consent"] else "désactivés")
        if action in ("activer", "desactiver"):
            game.run("UPDATE players SET consent=?2 WHERE g=?1 AND p=?3", action == "activer", a["p"])
            result = "Préférence enregistrée."
        elif action != "numero":
            row = game.run("""SELECT user_id FROM players JOIN characters ON persona=p AND guild_id=g
                              WHERE g=? AND number=? AND status='active'""", numero).fetchone()
            require(row and row[0] != i.user.id, "Numéro indisponible.")
            b = game.player(row[0])
            if action == "sms":
                require(0 < len(texte.strip()) <= 1500, "Saisis entre 1 et 1500 caractères.")
                game.sms(a, b)
            else:
                sql = "INSERT OR IGNORE INTO blocks VALUES(?,?,?)" if action == "bloquer" else "DELETE FROM blocks WHERE g=? AND p=? AND target=?"
                game.run(sql, a["p"], b["p"])
                result = "Liste de blocage mise à jour."
    if action == "sms":
        await i.response.defer(ephemeral=True)
        try:
            member = await i.guild.fetch_member(b["user_id"])
            await member.send(f"SMS RP du {a['number']}\n{texte}", allowed_mentions=discord.AllowedMentions.none())
            result = "SMS livré."
        except discord.HTTPException:
            result = "Livraison privée impossible."
    await reply(i, result)


@bot.tree.command()
async def de(interaction: discord.Interaction, faces: app_commands.Range[int,2,1000]=20,
             nombre: app_commands.Range[int,1,50]=1, modificateur: app_commands.Range[int,-1000,1000]=0,
             motif: app_commands.Range[str,1,300]=""):
    """Lancer des dés en RP."""
    with session(interaction) as game:
        guard(game, interaction.channel, interaction.user)
    rolls = [1 + secrets.randbelow(faces) for _ in range(nombre)]
    await interaction.response.send_message(
        f"{motif} {nombre}d{faces} {rolls} {modificateur:+} = **{sum(rolls)+modificateur}**\n"
        "Le sort d’un autre personnage nécessite son accord.", allowed_mentions=discord.AllowedMentions.none())

@bot.tree.command()
async def quete(interaction: discord.Interaction,
                action: Literal["liste","detail","accepter","progresser","abandonner","valider"]="liste",
                mission: Literal["cle","chemin","rubans"]=None, equipe: app_commands.Range[str,1,40]="Solo",
                joueur: discord.Member=None):
    """Consulter les objectifs, jouer ou valider une mission."""
    i = interaction
    with session(i) as game:
        if action == "valider":
            require(i.permissions.manage_guild and joueur, "Responsable et joueur requis.")
            a = game.player(joueur.id)
        else:
            a = game.player(i.user.id)
        result = quest_result(game, a, action, mission, equipe, i.user.id)
    await reply(i, result)


def quest_result(game, a, action, mission, equipe, actor):
    require(action == "liste" or mission, "Précise une mission.")
    if action not in ("liste","detail"):
        game.quest(a["p"], mission, action, equipe, actor)
    board = game.get("missions")
    lines = [f"Tableau <#{board}>" if board else "Missions"]
    for key in QUESTS if action == "liste" else [mission]:
        title, goals, limit, prior, reward = QUESTS[key]
        rows = game.run("SELECT * FROM missions WHERE g=? AND q=?", key).fetchall()
        used = sum(r["state"] == "en cours" for r in rows)
        prize = f"{reward} pièces" if reward else "récompense narrative"
        free=limit-used
        places="Complet" if free<=0 else "1 place libre" if free==1 else f"{free} places libres"
        lines.append(f"**{title}** ({key}) · {places} · prérequis {prior or 'aucun'} · {prize}")
        lines.append(" → ".join(goals))
        for r in rows:
            if r["p"] == a["p"]:
                lines.append(f"{r['team']} · {r['state']} · {r['step']}/{len(goals)}")
                if r["team"] != "Solo":
                    members = game.run("""SELECT name,step FROM missions JOIN characters
                        ON guild_id=g AND persona=p WHERE g=? AND q=? AND team=?
                        AND state='en cours' AND status='active'""", key, r["team"])
                    lines.extend(f"• {name} ({step}/{len(goals)})" for name, step in members)
    return "\n".join(lines)


@bot.tree.command()
@app_commands.default_permissions(manage_guild=True)
@app_commands.checks.has_permissions(manage_guild=True)
async def reglage(interaction: discord.Interaction, cle: str, valeur_json: str = ""):
    """Régler emplois, delai, rythme, fuseau, meteo, moderation, roles:ID, ressources ou lire journal."""
    with session(interaction) as game:
        game.lock()
        if cle == "journal":
            result = "\n".join(" · ".join(row) for row in game.run(
                "SELECT stamp,actor,detail FROM journal WHERE g=? ORDER BY rowid DESC LIMIT 12")) or "Journal vide."
        else:
            try:
                v = json.loads(valeur_json)
            except ValueError:
                raise Refus('JSON invalide. Exemple pour meteo — "Brume".')
            if cle == "emplois":
                require(isinstance(v, dict) and all(k.strip() and type(n) is int and 0<n<=1000000 for k,n in v.items()))
                v = {k.strip().casefold(): n for k,n in v.items()}
            elif cle == "expiration_paiement":
                require(type(v) is int and 1<=v<=900,"Durée attendue de 1 à 900 secondes.")
            elif cle == "delai":
                require(type(v) is int and 1 <= v <= 31536000)
            elif cle == "rythme":
                require(type(v) in (float,int) and 0 <= v <= 100)
                game.set(interaction.user.id, "origine", [time.time(), clock(game)])
            elif cle == "fuseau":
                require(isinstance(v, str))
                zone(v)
            elif cle == "meteo":
                require(isinstance(v, str) and 0 < len(v) <= 300)
            elif cle == "moderation":
                require(v in ("off", "avertir", "supprimer"))
            elif cle in PREVIEW["ressources"]:
                require(isinstance(v, str) and v.isdecimal() and interaction.guild.get_channel(int(v)))
            elif re.fullmatch(r"roles:[1-9][0-9]{0,19}", cle):
                require(isinstance(v, list) and all(isinstance(x,str) and x.isdecimal()
                        and interaction.guild.get_role(int(x)) for x in v))
            else:
                raise Refus("Clé inconnue.")
            game.set(interaction.user.id, cle, v)
            result = "Réglage enregistré."
    await reply(interaction, result)


TEST_LABEL = "🧪 MODE TEST"
labs = {}


async def test_reply(i, text, **kwargs):
    await reply(i, f"{TEST_LABEL}\n{text}", **kwargs)


def owner_key(i):
    require(i.guild_id == AUTHORIZED_GUILD_ID and i.guild and i.guild.owner_id == i.user.id,
            "Seul le propriétaire du serveur peut utiliser ces commandes.")
    return (i.guild_id, i.user.id)


def stop_lab(key, lab):
    if labs.get(key) is lab:
        labs.pop(key)
        lab.timer.cancel()
        lab.db.close()


def current_lab(key):
    lab = labs.get(key)
    if lab and time.monotonic() >= lab.until:
        stop_lab(key, lab)
        return None
    return lab


class Sandbox(Game):
    """Connexion indépendante, jamais liée au fichier des joueurs."""
    def __init__(self, key):
        self.key = key
        self.selected = None
        self.epoch="simulation-"+secrets.token_hex(16)
        self.metrics=[]
        self.timer = None
        self.reset = None
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        super().__init__(db, key[0])
        with db:
            db.execute("""CREATE TABLE characters(guild_id INTEGER,user_id INTEGER PRIMARY KEY,
                       name TEXT UNIQUE,age INTEGER,race TEXT,job TEXT,profile_data TEXT,
                       status TEXT DEFAULT 'active')""")
            db.execute("CREATE TABLE inbox(sender TEXT, recipient TEXT, body TEXT)")
            db.execute("CREATE TABLE lab_alerts(destinataire TEXT,publication INTEGER,PRIMARY KEY(destinataire,publication))")
            db.execute("CREATE TABLE lab_receipts(id INTEGER,operation TEXT,PRIMARY KEY(id,operation))")
            db.execute("CREATE TABLE rp_channels(guild_id INTEGER,channel_id INTEGER)")
            for table in ("fiche_channels","fiche_review_channels","character_announcement_channels",
                          "character_deletion_channels"):
                db.execute(f"CREATE TABLE {table}(guild_id INTEGER, channel_id INTEGER)")
            migrate(db)
            db.executemany("INSERT INTO rp_channels VALUES(?,?)",
                           [(self.g, cid) for cid in PREVIEW["lieux"].values()])
            self.set(key[1], "delai", 43200)
            self.audit(key[1], "Ouverture")

    def touch(self):
        if self.timer:
            self.timer.cancel()
        self.until = time.monotonic() + 1800
        self.timer = asyncio.get_running_loop().call_later(1800, stop_lab, self.key, self)

    def actor(self, name=None):
        if name is None:
            require(self.selected, "Crée ou sélectionne un personnage fictif.")
            return self.player(self.selected)
        row = self.db.execute("SELECT user_id FROM characters WHERE name=?", (name.strip().casefold(),)).fetchone()
        require(row, "Personnage fictif introuvable. Consulte /test liste.")
        return self.player(row[0])

    def get(self, key, default=None):
        if key == "missions":
            return None
        return super().get(key, default)

    def now(self):
        return time.time() + self.get("avance", 0)

    def virtual(self, lieu, fil, autorise):
        cid = PREVIEW["lieux"][lieu]
        guild = SimpleNamespace(id=int(self.g))
        require(not self.get("absent:"+cid,False),"Salon simulé supprimé.")
        actor=self.actor()
        roles=[SimpleNamespace(id=x) for x in self.get("membre:"+actor["p"],[])]
        member = SimpleNamespace(guild=guild, id=actor["user_id"], roles=roles)
        perms = SimpleNamespace(view_channel=autorise, send_messages=autorise)
        channel = SimpleNamespace(guild=guild, id=int(cid), name=lieu, permissions_for=lambda _: perms)
        require(accessible(self, channel, member), "Accès simulé refusé.")
        return lieu + (" / " + fil.strip() if fil.strip() else "")


def metric(lab, action, start, status, reference=0, incident_id=""):
    # Métadonnées uniquement. Ne jamais stocker options libres ou messages.
    lab.metrics.append((action,status,round((time.perf_counter()-start)*1000,2),
                        reference if type(reference) is int and 0<reference<1000000000 else 0,incident_id))


def button_metric(lab,action,start,result,done):
    if result.startswith("Erreur interne"):
        metric(lab,action,start,"incident",incident_id=result.split("référence ")[-1].split(".")[0])
    elif result in (EXPIRED,PAY_EXPIRED):
        metric(lab,action,start,"expiré")
    else:
        metric(lab,action,start,"succès" if done else "refus")


def dashboard(lab, page=None):
    from collections import Counter
    counts=Counter(r[1] for r in lab.metrics)
    races=sum(name=="systeme/concurrence" and result=="succès" for name,result,*_ in lab.metrics)
    if page is not None:
        pages=max(1,(len(lab.metrics)+11)//12)
        require(1<=page<=pages,f"Choisis une page entre 1 et {pages}.")
        integrity=lab.db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
        lines=[f"Rapport privé · page {page}/{pages} · concurrence réussie {races}",
               "Intégrité SQLite · "+("OK" if integrity else "à vérifier")]
        for index,(name,result,ms,ref,code) in enumerate(lab.metrics[(page-1)*12:page*12],(page-1)*12+1):
            lines.append(f"{index}. {name} · {result} · {ms} ms"+(f" · nº {ref}" if ref else "")+
                         (f" · incident {code}" if code else ""))
        return "\n".join(lines)
    def count(query,*args):
        return lab.run(query,*args).fetchone()[0]
    now=lab.now()
    selected=lab.run("SELECT name FROM characters WHERE guild_id=? AND user_id=?",lab.selected).fetchone()
    retired=count("SELECT count(*) FROM archives WHERE guild_id=?")+count(
        "SELECT count(*) FROM characters WHERE guild_id=? AND status IN ('archived','dead','deceased')")
    payments=count("""SELECT count(*) FROM payment_requests WHERE g=? AND state='attente'
        AND expires>? AND deadline>? AND environment=?""",now,time.monotonic(),lab.epoch)
    drafts=count("""SELECT count(*) FROM kn_posts WHERE g=? AND
        (state='attente' OR (state='aperçu' AND stamp+120>?))""",now)
    suspended=count("SELECT count(*) FROM kn_posts WHERE g=? AND state IN ('envoi','retrait')")
    active=", ".join(m for m in FORUMS if lab.get("actif:"+m,True)) or "aucun"
    def fmt(ts):
        return paris_date(ts).strftime("%d/%m %H:%M:%S")
    tz=lab.get("fuseau","UTC")
    rp=paris_date(clock(lab)) if tz=="Europe/Paris" else datetime.fromtimestamp(clock(lab),zone(tz))
    return (f"Session active · expiration dans {duration(lab.until-time.monotonic())}\n"
            f"Personnage · {selected[0] if selected else 'aucun'} · fiches courantes {count('SELECT count(*) FROM characters WHERE guild_id=?')} · archives et décès {retired}\n"
            f"Paris · réel {fmt(time.time())} · simulation {fmt(now)}\n"
            f"RP · {rp:%d/%m %H:%M:%S} {tz} · ×{lab.get('rythme',1)}\nModules actifs · {active}\n"
            f"En attente · paiements {payments} · KuroNet {drafts} · suspendus {suspended}\n"
            f"Succès {counts['succès']} · refus {counts['refus']} · incidents {counts['incident']} · confirmations expirées {counts['expiré']}")


def metric_name(fn,kw):
    module=kw.get("module","")
    raw=kw.get("action","")
    if fn.__name__=="lab_module":
        if module not in (*FORUMS,"systeme"):
            return "module"
        return module+"/"+(raw if raw in module_choices(module) else "autre")
    if fn.__name__=="test_net":
        return "kuronet/"+(raw if raw in LAB_NET_ACTIONS else "autre")
    choices=getattr(fn.__annotations__.get("action"),"__args__",())
    return fn.__name__+("/"+raw if raw in choices else "")


def simulation(fn):
    @functools.wraps(fn)
    async def dispatch(i, *args, **kwargs):
        key=owner_key(i)
        lab=current_lab(key)
        require(lab,"Session inactive ou expirée. Utilise /test activer.")
        lab.touch()
        start=time.perf_counter()
        name=metric_name(fn,kwargs)
        ref=kwargs.get("numero",0)
        try:
            with lab.db:
                lab.lock()
                lab.audit(lab.selected or "propriétaire",fn.__name__,f"commande-{i.id}")
                answer=fn(lab,*args,**kwargs)
            if answer is LAB_RESTART:
                lab_restart(lab)
                lab=labs[key]
                answer="Reprise de la base simulée. Les anciens boutons sont invalidés."
            elif isinstance(answer,functools.partial):
                answer=await asyncio.to_thread(answer)
        except Refus as exc:
            metric(lab,name,start,"expiré" if "expiré" in str(exc) else "refus",ref)
            raise
        except Exception as exc:
            msg=incident(exc)
            metric(lab,name,start,"incident",ref,msg.split("référence ")[-1].split(".")[0])
            return await test_reply(i,msg)
        if name not in ("systeme/rapport","systeme/diagnostic"):
            metric(lab,name,start,"succès",ref)
        if isinstance(answer,tuple):
            text,view=answer
            await test_reply(i,text,view=view)
        else:
            await test_reply(i,answer)
    return dispatch


class TestConfirm(ConfirmationView):
    """Réinitialisation uniquement. Une demande plus récente invalide la précédente."""
    def __init__(self,lab):
        super().__init__(timeout=60)
        self.lab=lab
        self.done=False
        self.deadline=time.monotonic()+60
        self.expires=lab.now()+60
        lab.reset=self

    async def finish(self,i,accept):
        lab=self.lab
        try:
            key=owner_key(i)
            require(key==lab.key and current_lab(key) is lab,STALE)
            require(not self.done and lab.reset is self,DONE)
            self.done=True
            require(time.monotonic()<self.deadline and lab.now()<self.expires,EXPIRED)
            if accept:
                fresh=Sandbox(key)
                stop_lab(key,lab)
                labs[key]=fresh
                fresh.touch()
                result="Données fictives effacées. Nouvelle session active."
            else:
                lab.touch()
                result="Réinitialisation annulée."
        except Refus as exc:
            result=str(exc)
        except Exception as exc:
            result=incident(exc)
        await finish_view(self,i,result,lab)

    @discord.ui.button(label="Confirmer",style=discord.ButtonStyle.danger)
    async def confirm(self,i,button):
        await self.finish(i,True)

    @discord.ui.button(label="Annuler")
    async def cancel_test(self,i,button):
        await self.finish(i,False)


test_group = app_commands.Group(name="test", description="Simulations privées du propriétaire", guild_only=True)
bot.tree.add_command(test_group)
TestPlace = Literal["Cimetière","Forêt interdite","Temple des divinités","Banque","Tribunal",
                    "Dimension des âmes","Souterrains","Arène"]
TestName = app_commands.Range[str, 1, 40]


@test_group.command(name="activer", description="Ouvrir une session isolée de 30 minutes d’inactivité")
async def start_test(interaction: discord.Interaction):
    key = owner_key(interaction)
    lab = current_lab(key)
    if not lab:
        lab = labs[key] = Sandbox(key)
    lab.touch()
    await test_reply(interaction, "Session privée active. Utilise uniquement /test. "
                     "Les messages ordinaires restent réels. Sortie ou 30 min d’inactivité = effacement.")


@test_group.command(name="desactiver", description="Quitter et effacer la session fictive")
async def end_test(interaction: discord.Interaction):
    key = owner_key(interaction)
    lab = current_lab(key)
    if lab:
        stop_lab(key, lab)
    await test_reply(interaction, "Session fermée. Les commandes ordinaires utilisent ton vrai personnage.")


@test_group.command(name="reinitialiser", description="Effacer les données fictives après confirmation")
@simulation
def reset_lab(i):
    return "Effacer tous les personnages, messages et opérations de cette simulation ?", TestConfirm(i)


@test_group.command(name="creer", description="Créer et sélectionner une fiche fictive validée")
@simulation
def creer(i, nom: TestName, age: app_commands.Range[int,1,100000], race: TestName, metier: app_commands.Range[str,1,150]):
    nom = nom.strip().casefold()
    require(nom and race.strip() and metier.strip() and not i.db.execute(
        "SELECT 1 FROM characters WHERE name=?", (nom,)).fetchone(), "Nom déjà pris ou champ vide.")
    data = json.dumps({"daily_life": f"Métier / Études : {metier}"})
    uid = i.run("INSERT INTO characters(guild_id,name,age,race,job,profile_data) VALUES(?,?,?,?,?,?)",
                nom, age, race, metier, data).lastrowid
    for job in re.split(r"[,;/+]| et ", metier.casefold()):
        if job.strip():
            jobs = i.get("emplois", {})
            jobs.setdefault(job.strip(), 50)
            i.set(uid, "emplois", jobs)
    i.selected = uid
    return f"{nom} sélectionné · numéro fictif {i.actor()['number']} · salaire par défaut 50 · délai 12 h."


@test_group.command(name="selectionner", description="Changer de personnage fictif par son nom")
@simulation
def selectionner(i, personnage: TestName):
    a = i.actor(personnage)
    i.selected = a["user_id"]
    return f"Personnage actif — {a['name']}"


@test_group.command(name="liste", description="Consulter les personnages fictifs et leurs soldes")
@simulation
def liste(i, page: app_commands.Range[int,1,100000]=1):
    rows = i.db.execute("""SELECT * FROM characters JOIN players ON persona=p
        ORDER BY user_id LIMIT 5 OFFSET ?""", ((page-1)*5,))
    return "\n".join(f"{'▶' if r['user_id']==i.selected else '•'} {r['name']} · {r['age']} ans · "
                     f"{r['race']} · {r['job']} · {r['money']} pièces · n° {r['number']}" for r in rows) or "Page vide."


@test_group.command(name="argent", description="Fixer le solde fictif à un montant précis")
@simulation
def argent_test(i, personnage: TestName, montant: app_commands.Range[int,0,1000000000]):
    a = i.actor(personnage)
    i.credit(a["p"], montant-a["money"])
    return f"{a['name']} possède {montant} pièces fictives."


@test_group.command(name="payer", description="Demander un transfert entre personnages fictifs")
@simulation
def paiement(i, personnage: TestName, montant: app_commands.Range[int,1,1000000000]):
    a, b = i.actor(), i.actor(personnage)
    return (f"{a['name']} → {b['name']} · {montant} pièces ?",
            PaymentDecision(i,i.key[1],a,b,montant,secrets.token_hex(16)))


@test_group.command(name="delai", description="Réinitialiser les délais de travail et de SMS fictifs")
@simulation
def delai(i, personnage: TestName):
    i.run("UPDATE players SET worked=0,sent=0 WHERE g=? AND p=?", i.actor(personnage)["p"])
    return "Délais fictifs réinitialisés."


@test_group.command(name="avancer", description="Faire passer 12 heures par défaut dans la simulation")
@simulation
def avancer(i, heures: app_commands.Range[int,1,8760]=12):
    i.set(i.key[1], "avance", i.get("avance", 0)+heures*3600)
    return f"Temps fictif avancé de {heures} h."


@test_group.command(name="salaire", description="Régler un salaire fictif et le délai commun en heures")
@simulation
def salaire(i, metier: TestName, montant: app_commands.Range[int,1,1000000],
            heures: app_commands.Range[int,1,720]=12):
    jobs = i.get("emplois", {})
    jobs[metier.strip().casefold()] = montant
    i.set(i.key[1], "emplois", jobs)
    i.set(i.key[1], "delai", heures*3600)
    return f"{metier} · {montant} pièces · délai commun {heures} h."


@test_group.command(name="travail", description="Tester le métier validé et son délai")
@simulation
def travail_test(i, activite: str=""):
    return work_result(i, i.actor(), activite)


@test_group.command(name="telephone", description="Gérer le téléphone et lire les SMS simulés")
@simulation
def telephone_test(i, action: Literal["numero","activer","desactiver","bloquer","debloquer","lire"]="numero",
                   personnage: TestName=None, message: app_commands.Range[int,1,100000]=1):
    a = i.actor()
    if action == "lire":
        row = i.db.execute("""SELECT name,body FROM inbox JOIN characters ON sender=persona
            WHERE recipient=? ORDER BY inbox.rowid DESC LIMIT 1 OFFSET ?""", (a["p"], message-1)).fetchone()
        return f"De {row[0]} — {row[1]}" if row else "Aucun SMS à cette position."
    if action in ("activer","desactiver"):
        i.run("UPDATE players SET consent=?2 WHERE g=?1 AND p=?3", action=="activer", a["p"])
    elif action in ("bloquer","debloquer"):
        require(personnage, "Indique un personnage fictif.")
        b = i.actor(personnage)
        require(b["p"] != a["p"])
        sql = "INSERT OR IGNORE INTO blocks VALUES(?,?,?)" if action=="bloquer" else "DELETE FROM blocks WHERE g=? AND p=? AND target=?"
        i.run(sql, a["p"], b["p"])
        return "Liste de blocage fictive mise à jour."
    return f"N° {a['number']} · SMS " + ("activés" if i.actor()["consent"] else "désactivés")


@test_group.command(name="sms", description="Envoyer uniquement dans la boîte fictive d’un personnage")
@simulation
def sms_test(i, texte:app_commands.Range[str,1,1500], personnage:TestName=None,
             panne:bool=False, numero:app_commands.Range[int,1,1000000000]=None):
    require(bool(personnage)!=bool(numero),"Indique soit le personnage, soit son numéro fictif.")
    if numero:
        row=i.run("""SELECT name FROM characters JOIN players ON persona=p AND guild_id=g
                     WHERE g=? AND number=? AND status='active'""",numero).fetchone()
        require(row,"Numéro fictif indisponible.")
        personnage=row[0]
    a, b = i.actor(), i.actor(personnage)
    i.sms(a, b)
    if panne:
        return "Échec de livraison simulé. Aucun SMS déposé."
    i.db.execute("INSERT INTO inbox VALUES(?,?,?)", (a["p"], b["p"], texte))
    return f"SMS simulé livré à {b['name']}. Lecture via /test telephone action:lire."


@test_group.command(name="deplacer", description="Simuler un déplacement dans un lieu ou un fil nommé")
@simulation
def move_test(i, destination: TestPlace, fil: TestName="", autorise: bool=True):
    place = i.virtual(destination, fil, autorise)
    a = i.actor()
    i.move(a, place, secrets.token_hex(16))
    return f"Départ simulé — {a['place'] or 'premier placement'} · Arrivée — {place}"


@test_group.command(name="localisation", description="Voir la position simulée")
@simulation
def position_test(i):
    place=i.actor()["place"]
    if place:
        i.virtual(place.split(" / ",1)[0],"",True)
    return place or "Aucun placement fictif."


@test_group.command(name="rp", description="Simuler une action, un refus d’accès ou un avertissement privé")
@simulation
def rp_test(i, lieu: TestPlace, fil: TestName="", autorise: bool=True,
            action: app_commands.Range[str,1,500]="Action fictive", supprimer: bool=False):
    mode=i.get("moderation","avertir")
    if mode=="off":
        return "Message direct simulé · modération inactive."
    supprimer=supprimer or mode=="supprimer"
    try:
        verify_place(i.actor(), i.virtual(lieu, fil, autorise), "/test deplacer")
    except Refus as exc:
        return f"Avertissement privé · {exc} " + ("Suppression simulée." if supprimer else "Message simulé conservé.")
    return f"Relais simulé accepté — {action}"


@test_group.command(name="quete", description="Tester les équipes, objectifs, validations et récompenses")
@simulation
def quest_test(i, action: Literal["liste","detail","accepter","progresser","abandonner","valider"]="liste",
               mission: Literal["cle","chemin","rubans"]=None, equipe: TestName="Solo", personnage: TestName=None):
    require(action == "valider" or personnage is None, "Sélectionne le personnage avec /test selectionner.")
    a = i.actor(personnage)
    return quest_result(i, a, action, mission, equipe, i.key[1])


@test_group.command(name="meteo", description="Consulter le calendrier fictif ou modifier sa météo")
@simulation
def weather_test(i, meteo: app_commands.Range[str,1,300]=None, fuseau:TestName=None,
                 rythme:app_commands.Range[float,0,100]=None):
    if fuseau:
        if fuseau!="Europe/Paris":
            zone(fuseau)
        i.set(i.key[1],"fuseau",fuseau)
    if rythme is not None:
        i.set(i.key[1],"origine",[i.now(),clock(i)])
        i.set(i.key[1],"rythme",rythme)
    if meteo:
        i.set(i.key[1], "meteo", meteo)
    name=i.get("fuseau","UTC")
    date=paris_date(clock(i)) if name=="Europe/Paris" else datetime.fromtimestamp(clock(i),zone(name))
    season=("hiver","printemps","été","automne")[date.month%12//3]
    return f"{date:%d/%m/%Y %H:%M} {name} · {season} · {i.get('meteo', 'Ciel dégagé')}"


@test_group.command(name="de", description="Simuler un jet privé")
@simulation
def dice_test(i, faces: app_commands.Range[int,2,1000]=20, nombre: app_commands.Range[int,1,50]=1,
              modificateur: app_commands.Range[int,-1000,1000]=0):
    a = i.actor()
    rolls = [1+secrets.randbelow(faces) for _ in range(nombre)]
    return f"{a['name']} · {rolls} {modificateur:+} = {sum(rolls)+modificateur}"


@test_group.command(name="fiche", description="Consulter ou simuler la validation et l’archivage d’une fiche fictive")
@simulation
def fiche_test(i, personnage: TestName,
               action: Literal["voir","attente","valider","archiver","deces","modifier","a_modifier",
                               "refuser","ajouter_image","roles","publication","archives"]="voir",
               metier:TestName=None,race:TestName=None,age:app_commands.Range[int,1,100000]=None,
               sexe:TestName=None,groupe:TestName=None,image:Literal["jpeg","png","webp","pdf"]=None,
               taille:app_commands.Range[int,1,100000000]=1000,responsable:bool=True):
    row = i.db.execute("SELECT * FROM characters WHERE name=?", (personnage.strip().casefold(),)).fetchone()
    require(row, "Fiche fictive introuvable.")
    states = {"attente":"pending", "valider":"active", "archiver":"archived", "deces":"deceased"}
    labels = {"pending":"en attente", "active":"validée", "archived":"archivée", "deceased":"décédée"}
    status = row["status"]
    data=json.loads(row["profile_data"])
    states.update(a_modifier="revision",refuser="rejected")
    labels.update(revision="à modifier",rejected="refusée")
    if action=="archives":
        return lab_system(i,"archives","","","",personnage,True)
    if action in ("roles","publication"):
        data.setdefault("identity",f"Race : {row['race']}\nÂge : {row['age']}")
        names,missing=profile_roles_for_character(data)
        if action=="roles":
            return f"Rôles simulés · {', '.join(names)} · champs manquants {', '.join(missing) or 'aucun'}"
        return f"Aperçu privé · {row['name']} · {labels[status]}\n"+data["identity"]+"\n"+data["daily_life"]+f"\nImages simulées · {len(data.get('images',[]))}"
    if action != "voir":
        require(status not in ("archived","deceased"), "Fiche fictive en lecture seule.")
        if action in ("modifier","ajouter_image"):
            require(row["user_id"]==i.selected,"Sélectionne le propriétaire fictif de cette fiche.")
            if action=="ajouter_image":
                require(image,"Choisis un format d’image fictive.")
                data.setdefault("images",[]).append(lab_media(image,taille,True))
            else:
                daily=data["daily_life"]
                ident=data.get("identity","")
                sexe=sexe or extract_profile_field(ident,"Sexe")
                groupe=groupe or extract_profile_field(daily,"Groupe")
                metier=metier or row["job"]
                age=age or row["age"]
                race=race or row["race"]
                data.update(identity=f"Race : {race}\nÂge : {age}\nSexe : {sexe}",
                            daily_life=f"Métier / Études : {metier}\nGroupe : {groupe}")
                i.run("UPDATE characters SET age=?2,race=?3,job=?4 WHERE guild_id=?1 AND persona=?5",
                      age,race,metier,row["persona"])
                status="pending"
            i.run("UPDATE characters SET profile_data=?2 WHERE guild_id=?1 AND persona=?3",
                  json.dumps(data),row["persona"])
        else:
            require(responsable,"Habilitation fictive requise.")
            status = states[action]
        i.run("UPDATE characters SET status=?2 WHERE guild_id=?1 AND user_id=?3", status, row["user_id"])
        i.audit(i.key[1], f"{action} {row['name']}")
    return f"{row['name']} · {row['age']} ans · {row['race']} · {row['job']} · {labels[status]}"


@test_group.command(name="journal", description="Lire les dernières opérations fictives")
@simulation
def journal_test(i):
    return "\n".join(f"{r[0]} · {r[1]} · {r[2]}" for r in i.run(
        "SELECT stamp,actor,detail FROM journal WHERE g=? ORDER BY rowid DESC LIMIT 15"))


def enabled(game, module):
    return isinstance(game, Sandbox) or bool(game.run(
        "SELECT 1 FROM ext_flags WHERE g=? AND module=? AND enabled=1", module).fetchone())


def forum_for(i, module, *rights):
    forum = i.guild.get_channel(int(FORUMS[module]))
    require(isinstance(forum, discord.ForumChannel), f"Forum {module} absent ou inaccessible.")
    for member, label in ((i.user, "Utilisateur"), (i.guild.me, "Rolevia")):
        perms = forum.permissions_for(member)
        for right in ("view_channel", *rights):
            if member == i.user and right in ("attach_files", "manage_threads"):
                continue
            require(getattr(perms, right), f"{label} · permission manquante dans {module} — {right}")
    return forum


def staff(i):
    return i.permissions.manage_guild


def delegated(game, i, module):
    row = game.run("SELECT delegate FROM ext_flags WHERE g=? AND module=?", module).fetchone()
    return bool(row and row[0] and any(str(r.id) == row[0] for r in i.user.roles))


@contextmanager
def extension(i, module):
    require(i.guild_id == AUTHORIZED_GUILD_ID and not current_lab((i.guild_id, i.user.id)))
    with session(i) as game:
        game.lock()
        require(enabled(game, module), f"Module {module} désactivé.")
        forum_for(i, module)
        yield game, game.player(i.user.id)


@bot.tree.command(name="extension", description="Activer un module ou le désactiver et définir son rôle RP habilité")
@app_commands.default_permissions(manage_guild=True)
@app_commands.checks.has_permissions(manage_guild=True)
async def extension_config(interaction: discord.Interaction, module: ModuleName, actif: bool,
                           role: discord.Role=None):
    if actif:
        forum_for(interaction, module)
    require(not role or not role.is_default(), "Choisis un rôle restreint.")
    with session(interaction) as game:
        game.run("INSERT OR REPLACE INTO ext_flags VALUES(?,?,?,?)", module, actif, str(role.id) if role else None)
        game.audit(interaction.user.id, f"Module {module} actif={actif} rôle={role.id if role else 'aucun'}")
    await reply(interaction, f"{module} · " + ("activé" if actif else "désactivé"))


def public_text(text):
    text = unicodedata.normalize("NFKC", text).strip()
    require(text and not re.search(r"@|<|https?://|discord\.gg|(?:\d[\s.()+-]*){5}|\b(?:hrp|adresse|téléphone|gps|coordonnées|identité secrète)\b|[\u200b-\u200f]", text, re.I),
            "Contenu public refusé. Retire coordonnées, mentions, liens et données privées.")
    return discord.utils.escape_markdown(text)


def check_length(label,text,limit):
    excess=len(text)-limit
    require(excess<=0, f"{label} · limite de {limit} caractères, {len(text)} saisis. Retire {excess} caractère"+("s." if excess!=1 else "."))


def keywords_for(text):
    if not text:
        return []
    words=[]
    for part in text.split(","):
        word=part.strip().casefold()
        require(word,"Mot-clé vide entre deux séparateurs.")
        check_length("Mot-clé",word,24)
        require(re.search(r"[^_\W]",word),"Mot-clé invalide. Ajoute une lettre ou un chiffre.")
        require(re.fullmatch(r"[\w-]+",word),"Caractères interdits dans le mot-clé. Utilise lettres, chiffres, tirets ou underscores.")
        public_text(word)
        if word not in words:
            words.append(word)
    require(len(words)<=3,"Trois mots-clés distincts maximum, séparés par des virgules.")
    return words


def kn_profile(game, a, alias, bio="", image=""):
    check_length("Biographie",bio,250)
    check_length("Pseudonyme",alias.strip(),30)
    alias = alias.strip().casefold()
    require(re.fullmatch(r"[\w-]{2,30}", alias) and public_text(alias), "Pseudo RP invalide.")
    require(not game.run("SELECT 1 FROM kn_profiles WHERE g=? AND alias=? AND p<>?", alias, a["p"]).fetchone(),
            "Pseudo indisponible.")
    existing=game.run("SELECT alias FROM kn_profiles WHERE g=? AND p=?",a["p"]).fetchone()
    require(not existing or existing[0]==alias,"Le pseudo est réservé à vie à cette fiche.")
    game.run("""INSERT INTO kn_profiles(g,p,alias,bio,image) VALUES(?,?,?,?,?)
        ON CONFLICT(g,p) DO UPDATE SET alias=excluded.alias,bio=excluded.bio,image=excluded.image,approved=0""",
        a["p"], alias, public_text(bio) if bio else "", image)


def kn_target(game, alias):
    row = game.run("SELECT * FROM kn_profiles WHERE g=? AND alias=?", alias.strip().casefold()).fetchone()
    require(row, "Profil introuvable.")
    return row


def blocked(game, p, q):
    return game.run("""SELECT 1 FROM blocks WHERE g=?1 AND ((p=?2 AND target=?3) OR (p=?3 AND target=?2))
        UNION ALL SELECT 1 FROM kn_edges WHERE g=?1 AND kind='bloc'
        AND ((p=?2 AND target=?3) OR (p=?3 AND target=?2))""", p, q).fetchone()


def kn_link(game, p, q, kind, add):
    require(p != q, "Sélectionne un autre profil.")
    if add:
        require(kind == "bloc" or not blocked(game,p,q), "Interaction indisponible.")
        if kind == "bloc":
            for src,dst in ((p,q),(q,p)):
                game.run("""DELETE FROM kn_hits WHERE g=?1 AND uid IN
                    (SELECT CAST(user_id AS TEXT) FROM characters WHERE guild_id=?1 AND persona=?2)
                    AND (id IN (SELECT id FROM kn_posts WHERE g=?1 AND p=?3) OR
                    substr(emoji,1,instr(emoji,'/')-1) IN (SELECT message FROM kn_posts WHERE g=?1 AND p=?3))""",src,dst)
                if isinstance(game,Sandbox):
                    game.db.execute("""DELETE FROM lab_alerts WHERE destinataire=? AND publication IN
                        (SELECT id FROM kn_posts WHERE p=?)""",(src,dst))
            game.run("""DELETE FROM kn_edges WHERE g=?1 AND kind='abonnement'
                      AND ((p=?2 AND target=?3) OR (p=?3 AND target=?2))""", p,q)
        game.run("INSERT OR IGNORE INTO kn_edges VALUES(?,?,?,?)", p,q,kind)
    else:
        game.run("DELETE FROM kn_edges WHERE g=? AND p=? AND target=? AND kind=?",p,q,kind)


def post(game, number, state="visible"):
    row = game.run("SELECT * FROM kn_posts WHERE g=? AND id=?", number).fetchone()
    require(row, "Publication introuvable.")
    if row["state"]=="retiré":
        raise Refus("Ce commentaire a déjà été retiré." if row["parent"] else "Cette publication a déjà été retirée.")
    require(row["state"]==state, "Cette demande a déjà été traitée ou n’est pas à cette étape.")
    if row["state"]=="aperçu":
        require(game.now()<row["stamp"]+120, "Cet aperçu a expiré.")
    for ref in (row["parent"],row["original"]):
        if ref:
            require(game.run("SELECT 1 FROM kn_posts WHERE g=? AND id=? AND state='visible'",ref).fetchone(),
                    "Discussion ou publication d’origine indisponible.")
    return row


def retire_content(g, number):
    """Conserver les références de modération, sans texte, photo, alias ni révision lisible."""
    g.lock()
    rows=list(g.run("""SELECT id,message FROM kn_posts WHERE g=?1 AND
        (id=?2 OR parent=?2 OR original=?2 OR original IN
        (SELECT id FROM kn_posts WHERE g=?1 AND parent=?2))""",number))
    for n,mid in rows:
        g.run("""UPDATE kn_posts SET state='retiré',body='',alias='',words='',tag='',photo='',alt=''
                 WHERE g=? AND id=?""",n)
        g.run("DELETE FROM kn_hits WHERE g=? AND id=?",n)
        if mid:
            g.run("DELETE FROM kn_hits WHERE g=? AND emoji LIKE ?",f"{mid}/%")
        if isinstance(g,Sandbox):
            g.db.execute("DELETE FROM lab_alerts WHERE publication=?",(n,))


def interaction_allowed(g, p, row):
    root=post(g,row["parent"]) if row["parent"] else row
    require(not blocked(g,p,row["p"]) and not blocked(g,p,root["p"]),
            "Interaction indisponible en raison d’un blocage.")


def kn_draft(game, a, token, body, keywords="", tag="", parent=None, photo="", alt="", original=None):
    profile = game.run("SELECT alias FROM kn_profiles WHERE g=? AND p=?", a["p"]).fetchone()
    require(profile, "Crée ton profil KuroNet.")
    words=keywords_for(keywords)
    check_length("Publication",body,1000)
    check_length("Description de l’image",alt,150)
    if parent:
        root = post(game, parent)
        require(not root["parent"] and not blocked(game,a["p"],root["p"]), "Commentaire indisponible.")
    require(not photo or alt.strip(), "Décris la photo autorisée.")
    body = public_text(body)
    require(len(body)<=1200, "Texte trop long après échappement.")
    cur = game.run("""INSERT OR IGNORE INTO kn_posts(g,p,uid,alias,body,words,tag,photo,alt,parent,state,stamp,token,original)
        VALUES(?,?,?,?,?,?,?,?,?,?,'aperçu',?,?,?)""", a["p"],str(a["user_id"]),profile[0],body,
        " ".join("#"+w for w in words),tag,photo,public_text(alt) if alt else "",parent,int(game.now()),str(token),original)
    require(cur.rowcount, "Demande déjà reçue.")
    return post(game, cur.lastrowid, "aperçu")


def kn_render(row):
    return f"**{row['alias']}** · KuroNet nº {row['original'] or row['id']}\n{row['body']}\n{row['words']}" + (
        f"\nPhoto — {row['alt']}" if row["photo"] else "")


def kn_feed(game, p, followed=False):
    lines = []
    for r in game.run("""SELECT * FROM kn_posts WHERE g=? AND state='visible' AND parent IS NULL
                         ORDER BY stamp DESC,id DESC"""):
        if blocked(game,p,r["p"]):
            continue
        kinds = {x[0] for x in game.run("SELECT kind FROM kn_edges WHERE g=? AND p=? AND target=?",p,r["p"])}
        if "sourdine" in kinds or (followed and "abonnement" not in kinds):
            continue
        link = f"https://discord.com/channels/{game.g}/{r['thread']}/{r['message']}" if r["message"] and not isinstance(game,Sandbox) else ""
        lines.append(kn_render(r)[:190]+" "+link)
        if len(lines)==6:
            break
    return "\n".join(lines) or "Aucune publication."


def trends(game,viewer=None):
    rows=game.run("""WITH hits AS (
        SELECT parent id,uid,p actor,p target FROM kn_posts
          WHERE g=?1 AND state='visible' AND parent IS NOT NULL AND stamp>?2
        UNION ALL SELECT h.id,h.uid,c.persona,t.p FROM kn_hits h
          JOIN kn_posts t ON t.g=h.g AND t.message=substr(h.emoji,1,instr(h.emoji,'/')-1)
          LEFT JOIN characters c ON c.guild_id=h.g AND c.user_id=h.uid AND c.status='active'
          WHERE h.g=?1 AND h.stamp>?2 AND t.state='visible')
        SELECT n.id,n.alias,n.p,h.uid,h.actor,h.target FROM kn_posts n JOIN hits h ON n.id=h.id
        WHERE n.g=?1 AND n.parent IS NULL AND n.state='visible' AND n.uid<>h.uid""", game.now()-604800)
    scores={}
    for n,alias,author,uid,actor,target in rows:
        if viewer and blocked(game,viewer,author):
            continue
        if actor and (blocked(game,actor,author) or blocked(game,actor,target)):
            continue
        scores.setdefault((n,alias),set()).add(uid)
    return [dict(id=n,alias=alias,score=len(users)) for (n,alias),users in
            sorted(scores.items(),key=lambda x:(-len(x[1]),-x[0][0]))[:10]]


def trend_text(g,viewer):
    lines=["🔥 Tendances KuroNet · 7 jours"]
    for rank,row in enumerate(trends(g,viewer),1):
        icon={1:"🥇",2:"🥈",3:"🥉"}.get(rank,f"{rank}.")
        count=row["score"]
        lines.append(f"{icon} {row['alias']} · nº {row['id']} · {count} "+("participant unique" if count==1 else "participants uniques"))
    return "\n".join(lines) if len(lines)>1 else "Aucune interaction éligible sur sept jours."


kuronet = app_commands.Group(name="kuronet", description="Réseau RP à distance", guild_only=True)
bot.tree.add_command(kuronet)


def media_url(image):
    if image:
        require(image.content_type in ("image/png","image/jpeg","image/webp") and image.size<=5000000,
                "Image autorisée PNG, JPEG ou WebP, 5 Mo maximum.")
        return image.url
    return ""


@kuronet.command(name="profil", description="Enregistrer son profil RP ou consulter un pseudo")
async def profile_net(interaction: discord.Interaction, pseudo: TestName, bio: app_commands.Range[str,1,250]=None,
                      image: discord.Attachment=None, consulter: bool=False):
    with extension(interaction,"kuronet") as (game,a):
        if not consulter:
            kn_profile(game,a,pseudo,bio or "",media_url(image))
        row = kn_target(game,pseudo)
        require(row["p"]==a["p"] or row["approved"]==1,"Profil non publié.")
        require(not blocked(game,a["p"],row["p"]),"Profil indisponible.")
        text = ("" if row["approved"]==1 else "Profil privé en attente de validation.\n")+f"{row['alias']} · {row['bio']}\n{row['image']}"
    await reply(interaction,text)


@kuronet.command(name="profils",description="Contrôler les pseudonymes, biographies et droits des images")
async def review_profile(interaction:discord.Interaction,pseudo:TestName=None):
    require(staff(interaction),"Permission Gérer le serveur requise.")
    with extension(interaction,"kuronet") as (game,a):
        if not pseudo:
            text="\n".join(r[0] for r in game.run("SELECT alias FROM kn_profiles WHERE g=? AND approved=0 LIMIT 40"))
            view=None
        else:
            profile=kn_target(game,pseudo)
            require(profile["p"]!=a["p"] and not profile["approved"])
            text=f"Autoriser ce profil après contrôle ?\n{profile['alias']} · {profile['bio']}\n{profile['image']}"
            def approve(g,actor):
                g.active(profile["p"])
                require(g.run("""UPDATE kn_profiles SET approved=1 WHERE g=? AND p=? AND alias=?
                    AND bio=? AND image=? AND approved=0""",profile["p"],profile["alias"],profile["bio"],profile["image"]).rowcount,
                    "Le profil a changé.")
                return "Profil approuvé."
            view=PrivateDecision(interaction,a["p"],"kuronet",approve,requires_staff=True)
    await reply(interaction,text or "Aucun profil à contrôler.",view=view)


def check_tag(forum, tag):
    match = next((t for t in forum.available_tags if t.name == tag), None)
    require(match or (not tag and not forum.flags.require_tag), "Choisis un tag existant du forum.")
    return [match] if match else []


class PrivateDecision(RealControls, ConfirmationView):
    def __init__(self, i, persona, module, apply, requires_staff=False):
        self.requires_staff=requires_staff
        super().__init__(timeout=120)
        self.owner, self.persona, self.module, self.apply = i.user.id, persona, module, apply
        self.done = False
        self.deadline = time.monotonic()+120

    async def decide(self, i, accept):
        try:
            require(i.user.id==self.owner and i.guild_id==AUTHORIZED_GUILD_ID,"Demande réservée à son auteur.")
            require(not self.done,DONE)
            self.done = True
            require(not self.requires_staff or staff(i),"Habilitation de modération requise.")
            with extension(i,self.module) as (game,a):
                require(time.monotonic()<self.deadline,EXPIRED)
                require(a["p"]==self.persona, SWITCHED)
                result = self.apply(game,dict(a,interaction=i)) if accept else "Opération annulée."
        except Refus as exc:
            result = str(exc)
        except Exception as exc:
            result=incident(exc)
        await finish_view(self,i,result)

    @discord.ui.button(label="Confirmer", style=discord.ButtonStyle.success)
    async def yes(self,i,button):
        await self.decide(i,True)

    @discord.ui.button(label="Annuler")
    async def no(self,i,button):
        await self.decide(i,False)


async def preview_net(i, texte, mots="", tag="", parent=None, photo=None, description="", original=None):
    with extension(i,"kuronet") as (game,a):
        forum = forum_for(i,"kuronet","read_message_history" if original else "send_messages_in_threads" if parent else "send_messages")
        require(game.run("SELECT 1 FROM kn_profiles WHERE g=? AND p=? AND approved=1",a["p"]).fetchone(),
                "Profil non validé. Consulte /kuronet profil.")
        if original:
            old = post(game,original)
            require(old["p"]==a["p"] or staff(i), "Auteur ou staff uniquement.")
            parent,tag = old["parent"],old["tag"]
            require(not old["photo"], "Retire la publication photo puis soumets-en une nouvelle.")
        if not parent:
            check_tag(forum,tag)
        if "palais" in tag.casefold():
            require(delegated(game,i,"kuronet"), "Représentant du Palais requis.")
        if "tendance" in tag.casefold():
            require(staff(i),"Modération requise.")
        row = kn_draft(game,a,i.id,texte,mots,tag,parent,media_url(photo),description,original)
        if original:
            game.run("UPDATE kn_posts SET alias=?2 WHERE g=?1 AND id=?3",old["alias"],row["id"])
            row = post(game,row["id"],"aperçu")
    def submit(g, actor):
        pending=post(g,row["id"],"aperçu")
        interaction_allowed(g,actor["p"],pending)
        if "palais" in tag.casefold():
            require(delegated(g,actor["interaction"],"kuronet"),"Mandat du Palais requis.")
        if "tendance" in tag.casefold():
            require(staff(actor["interaction"]),"Modération requise.")
        if original:
            require(old["p"]==actor["p"] or staff(actor["interaction"]),"Habilitation retirée.")
        require(g.run("""UPDATE kn_posts SET state='attente' WHERE g=? AND id=? AND p=? AND state='aperçu'
                      AND stamp>=?""",row["id"],actor["p"],int(g.now())-120).rowcount)
        return "Soumis au staff pour contrôle de confidentialité et des droits."
    await reply(i, "Aperçu privé · confirme uniquement du RP public et des images autorisées.\n"+
                kn_render(row)+"\n"+row["photo"],view=PrivateDecision(i,a["p"],"kuronet",submit))


@kuronet.command(name="publier", description="Prévisualiser une publication RP")
async def publish_net(interaction: discord.Interaction, texte: app_commands.Range[str,1,1000],
                      mots: str="", tag: str="", photo: discord.Attachment=None,
                      description: app_commands.Range[str,1,150]=""):
    await preview_net(interaction,texte,mots,tag,photo=photo,description=description)


@kuronet.command(name="commenter", description="Prévisualiser une réponse à une publication")
async def comment_net(interaction: discord.Interaction, publication:int, texte: app_commands.Range[str,1,1000]):
    await preview_net(interaction,texte,parent=publication)


@kuronet.command(name="modifier", description="Soumettre une nouvelle version du texte")
async def edit_net(interaction: discord.Interaction, publication:int, texte: app_commands.Range[str,1,1000]):
    await preview_net(interaction,texte,original=publication)


def register_relation(name,kind,add):
    @kuronet.command(name=name,description="Gérer une relation KuroNet par pseudo RP")
    async def relation(interaction:discord.Interaction,pseudo:TestName):
        with extension(interaction,"kuronet") as (game,a):
            kn_link(game,a["p"],kn_target(game,pseudo)["p"],kind,add)
        await reply(interaction,"Relation mise à jour. Le blocage ne masque pas les messages publics sur Discord.")


for relation_name, relation_kind, add_relation in (
    ("suivre","abonnement",True),("ne_plus_suivre","abonnement",False),
    ("bloquer","bloc",True),("debloquer","bloc",False),("masquer","sourdine",True),("afficher","sourdine",False)):
    register_relation(relation_name,relation_kind,add_relation)


@kuronet.command(name="fil",description="Voir les dernières publications ou les abonnements")
async def feed_net(interaction:discord.Interaction,abonnements:bool=False):
    with extension(interaction,"kuronet") as (game,a):
        text = kn_feed(game,a["p"],abonnements)
    await reply(interaction,text)


@kuronet.command(name="notifications",description="Activer ou couper le bulletin privé des abonnements")
async def notify_net(interaction:discord.Interaction,activer:bool=True):
    with extension(interaction,"kuronet") as (game,a):
        require(game.run("UPDATE kn_profiles SET notify=?2 WHERE g=?1 AND p=?3",activer,a["p"]).rowcount,
                "Crée ton profil.")
    await reply(interaction,"Notifications privées activées." if activer else "Notifications désactivées.")


@kuronet.command(name="signaler",description="Transmettre un signalement confidentiel au staff")
async def flag_net(interaction:discord.Interaction,publication:int,motif:app_commands.Range[str,1,350]):
    with extension(interaction,"kuronet") as (game,a):
        post(game,publication)
        game.run("INSERT OR IGNORE INTO kn_flags VALUES(?,?,?,?)",publication,a["p"],motif)
    await reply(interaction,"Signalement confidentiel enregistré.")


@kuronet.command(name="tendances",description="Sélection privée sur sept jours pour la modération")
async def trends_net(interaction:discord.Interaction):
    require(staff(interaction),"Permission Gérer le serveur requise.")
    with extension(interaction,"kuronet") as (game,a):
        result = trend_text(game,a["p"])
    await reply(interaction,result)


def claim_post(g, number, reviewer, remove=False):
    row = post(g,number,"visible" if remove else "attente")
    require(not g.run("SELECT 1 FROM kn_posts WHERE g=? AND original=? AND state='envoi'",number).fetchone(),
            "Une révision est en cours.")
    if not remove:
        g.active(row["p"])
        require(str(reviewer)!=row["uid"], "Un autre responsable doit valider.")
        if row["parent"]:
            interaction_allowed(g,row["p"],row)
        if row["original"]:
            post(g,row["original"])
            require(not g.run("SELECT 1 FROM kn_posts WHERE g=? AND original=? AND state='envoi'",row["original"]).fetchone())
    require(g.run("UPDATE kn_posts SET state=?2,reviewer=?3 WHERE g=?1 AND id=?4 AND state=?5",
            "retrait" if remove else "envoi",str(reviewer),number,row["state"]).rowcount)
    return row


async def notify_followers(guild, number):
    with database_connection() as db:
        g = Game(db,guild.id)
        row = post(g,number)
        followers = list(g.run("""SELECT c.user_id,c.persona FROM characters c JOIN kn_profiles k ON k.p=c.persona
            JOIN kn_edges e ON e.g=k.g AND e.p=k.p WHERE k.g=? AND c.guild_id=k.g AND c.status='active'
            AND k.notify=1 AND e.kind='abonnement' AND e.target=?""",row["p"]))
    for uid,p in followers:
        member = guild.get_member(uid)
        forum = guild.get_channel(int(FORUMS["kuronet"]))
        if not member or not forum or not forum.permissions_for(member).view_channel:
            continue
        with database_connection() as db:
            g = Game(db,guild.id)
            if not enabled(g,"kuronet") or not g.run(
                    "SELECT 1 FROM kn_posts WHERE g=? AND id=? AND state='visible'",number).fetchone():
                break
            if blocked(g,p,row["p"]) or not g.run("""SELECT 1 FROM kn_profiles k JOIN characters c ON persona=k.p
                JOIN kn_edges e ON e.g=k.g AND e.p=k.p WHERE k.g=?1 AND k.p=?2 AND notify=1 AND status='active'
                AND c.guild_id=k.g AND e.target=?3 AND e.kind='abonnement' AND NOT EXISTS
                (SELECT 1 FROM kn_edges WHERE g=?1 AND p=?2 AND target=?3 AND kind='sourdine')""",p,row["p"]).fetchone():
                continue
        try:
            await member.send("KuroNet · nouvelle publication dans tes abonnements. Consulte /kuronet fil.",
                              allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            continue


async def deliver_net(i,number,remove=False):
    await i.response.defer(ephemeral=True)
    if not remove:
        require(staff(i),"Modération requise.")
        with extension(i,"kuronet") as (g,actor):
            uid=int(post(g,number,"attente")["uid"])
        try:
            author=await i.guild.fetch_member(uid)
        except discord.HTTPException:
            raise Refus("Auteur absent ou vérification du membre indisponible.")
    with extension(i,"kuronet") as (game,a):
        candidate = post(game,number,"visible" if remove else "attente")
        require(staff(i) or (remove and a["p"]==candidate["p"]), "Tu dois être l’auteur de ce contenu ou disposer d’une habilitation de modération.")
        right = "send_messages_in_threads" if candidate["parent"] else "send_messages"
        editing=remove or candidate["original"]
        forum = forum_for(i,"kuronet","read_message_history" if editing else right)
        tags = [] if candidate["parent"] or editing else check_tag(forum,candidate["tag"])
        if any(t.moderated for t in tags):
            forum_for(i,"kuronet","manage_threads")
        if not remove:
            require(game.run("SELECT 1 FROM kn_profiles WHERE g=? AND p=? AND approved=1",candidate["p"]).fetchone(),
                    "Le profil a changé. Vérifie sa validation.")
        if candidate["photo"] and not remove:
            forum_for(i,"kuronet","embed_links")
        if not remove:
            perms=forum.permissions_for(author)
            require(perms.view_channel and getattr(perms,right),"L’auteur n’a plus accès au forum.")
            if "palais" in candidate["tag"].casefold():
                require(delegated(game,SimpleNamespace(user=author),"kuronet"),"Mandat du Palais à vérifier.")
            if "tendance" in candidate["tag"].casefold():
                require(author.guild_permissions.manage_guild,"Modération requise pour Tendances.")
        row = claim_post(game,number,i.user.id,remove)
        target = post(game,row["original"]) if row["original"] else row
        root = post(game,row["parent"]) if row["parent"] else target
    safe = discord.AllowedMentions.none()
    text = kn_render(row)
    kwargs = {"content":text,"allowed_mentions":safe,"silent":True}
    if row["photo"]:
        kwargs["embed"] = discord.Embed(description=row["alt"]).set_image(url=row["photo"])
    try:
        if remove or row["original"] or row["parent"]:
            thread = i.guild.get_thread(int(root["thread"])) or await i.guild.fetch_channel(int(root["thread"]))
            require(isinstance(thread,discord.Thread) and thread.parent_id==forum.id and
                    not thread.archived and not thread.locked,"Fil absent, verrouillé ou archivé.")
            if remove or row["original"]:
                msg = await thread.fetch_message(int(target["message"]))
                require(msg.author.id==i.guild.me.id)
                await msg.edit(content="Publication retirée." if remove else text, embed=None,allowed_mentions=safe)
            else:
                msg = await thread.send(**kwargs)
        else:
            thread,msg = await forum.create_thread(name=f"KuroNet · {number}",applied_tags=tags,**kwargs)
    except (discord.HTTPException,Refus) as exc:
        return await reply(i,f"Envoi suspendu nº {number} ({exc}). Vérifier le forum avant toute reprise.")
    with database_connection() as db:
        g = Game(db,i.guild_id)
        g.lock()
        state = "retiré" if remove else "révision" if row["original"] else "visible"
        require(g.run("""UPDATE kn_posts SET state=?2,thread=?3,message=?4,stamp=?5
                         WHERE g=?1 AND id=?6 AND state=?7""",
              state,str(thread.id),None if row["original"] else str(msg.id),int(g.now()),number,
              "retrait" if remove else "envoi").rowcount,
              "État modifié pendant l’opération. Vérifie le fil avant toute reprise.")
        if remove:
            retire_content(g,number)
        if row["original"]:
            g.run("UPDATE kn_posts SET body=?2,words=?3 WHERE g=?1 AND id=?4",row["body"],row["words"],row["original"])
    await reply(i,f"KuroNet nº {number} · {state}")
    if state=="visible" and not row["parent"]:
        await notify_followers(i.guild,number)


@kuronet.command(name="retirer",description="Retirer le contenu de son message ou modérer un contenu")
async def remove_net(interaction:discord.Interaction,publication:int):
    await deliver_net(interaction,publication,True)


@kuronet.command(name="moderation",description="Examiner les demandes, photos, droits, données sensibles et signalements")
async def review_net(interaction:discord.Interaction,action:Literal["attente","voir","valider","refuser","signalements","suspendus"],
                     numero:int=None):
    require(staff(interaction),"Permission Gérer le serveur requise.")
    if action=="valider":
        return await deliver_net(interaction,numero)
    with extension(interaction,"kuronet") as (game,a):
        if action=="voir":
            row = post(game,numero,"attente")
            text = f"Tag {row['tag']} · réponse {row['parent']} · vérifier confidentialité et droits\n{kn_render(row)}\n{row['photo']}"
        elif action=="refuser":
            require(game.run("UPDATE kn_posts SET state='refusé',reviewer=?2 WHERE g=?1 AND id=?3 AND state='attente'",
                    str(interaction.user.id),numero).rowcount)
            text = "Refus enregistré."
        elif action=="signalements":
            text = "\n".join(f"{r[0]} · {r[1]}" for r in game.run("SELECT id,reason FROM kn_flags WHERE g=? ORDER BY rowid DESC LIMIT 10"))
        else:
            states = ("attente","attente") if action=="attente" else ("envoi","retrait")
            text = "\n".join(f"{r[0]} · {r[1]} · {r[2]}" for r in game.run(
                "SELECT id,alias,state FROM kn_posts WHERE g=? AND state IN (?,?) ORDER BY id LIMIT 30",*states))
    await reply(interaction,text or "Aucune entrée.")


@kuronet.command(name="rapprocher",description="Après interruption, relier un message déjà publié sans le renvoyer")
async def reconcile_net(interaction:discord.Interaction,numero:int,fil:discord.Thread,message:str):
    require(staff(interaction) and str(fil.parent_id)==FORUMS["kuronet"] and re.fullmatch(r"[0-9]{15,20}",message))
    with extension(interaction,"kuronet") as (g,a):
        forum_for(interaction,"kuronet","read_message_history")
        require(g.run("SELECT 1 FROM kn_posts WHERE g=? AND id=? AND state IN ('envoi','retrait')",numero).fetchone())
    await interaction.response.defer(ephemeral=True)
    msg=await fil.fetch_message(int(message))
    require(msg.author.id==interaction.guild.me.id)
    with extension(interaction,"kuronet") as (g,a):
        row=g.run("SELECT * FROM kn_posts WHERE g=? AND id=? AND state IN ('envoi','retrait')",numero).fetchone()
        require(row)
        if row["state"]=="retrait":
            require(row["message"]==str(msg.id) and msg.content=="Publication retirée.")
            retire_content(g,numero)
        else:
            require(msg.content==kn_render(row),"Contenu non vérifiable, aucun renvoi.")
            if row["original"]:
                require(post(g,row["original"])["message"]==str(msg.id))
                g.run("UPDATE kn_posts SET body=?2,words=?3 WHERE g=?1 AND id=?4",row["body"],row["words"],row["original"])
                g.run("UPDATE kn_posts SET state='révision' WHERE g=? AND id=?",numero)
            else:
                if row["parent"]:
                    require(post(g,row["parent"])["thread"]==str(fil.id))
                else:
                    require(fil.id==msg.id)
                g.run("UPDATE kn_posts SET state='visible',thread=?2,message=?3 WHERE g=?1 AND id=?4",str(fil.id),message,numero)
    await reply(interaction,"Message rapproché sans renvoi.")


def record_reaction(payload,add):
    if payload.guild_id!=AUTHORIZED_GUILD_ID or (add and (not payload.member or payload.member.bot)):
        return
    channel = bot.get_channel(payload.channel_id)
    if getattr(channel,"parent_id",None)!=int(FORUMS["kuronet"]):
        return
    with database_connection() as db:
        g = Game(db,payload.guild_id)
        if not enabled(g,"kuronet"):
            return
        g.lock()
        r = g.run("SELECT * FROM kn_posts WHERE g=? AND message=? AND state='visible'",str(payload.message_id)).fetchone()
        if not r:
            return
        args = (r["parent"] or r["id"],str(payload.user_id),f"{payload.message_id}/{payload.emoji}")
        if add:
            actor=g.run("SELECT persona FROM characters WHERE guild_id=? AND user_id=? AND status='active'",payload.user_id).fetchone()
            try:
                interaction_allowed(g,actor[0] if actor else "",r)
            except Refus:
                return
            g.run("INSERT OR REPLACE INTO kn_hits VALUES(?,?,?,?,?)",*args,int(g.now()))
        else:
            g.run("DELETE FROM kn_hits WHERE g=? AND id=? AND uid=? AND emoji=?",*args)


def clear_native(g,mid,deleted=False,emoji=None):
    if deleted:
        r=g.run("SELECT id FROM kn_posts WHERE g=? AND message=?",str(mid)).fetchone()
        if r:
            retire_content(g,r[0])
    if emoji is None:
        g.run("DELETE FROM kn_hits WHERE g=? AND emoji LIKE ?",f"{mid}/%")
    else:
        g.run("DELETE FROM kn_hits WHERE g=? AND emoji=?",f"{mid}/{emoji}")


def native_update(payload,ids,deleted=False,emoji=None):
    if payload.guild_id!=AUTHORIZED_GUILD_ID:
        return
    channel=bot.get_channel(payload.channel_id)
    if getattr(channel,"parent_id",None)!=int(FORUMS["kuronet"]):
        return
    with database_connection() as db:
        g=Game(db,payload.guild_id)
        if enabled(g,"kuronet"):
            for mid in ids:
                clear_native(g,mid,deleted,emoji)


@bot.listen()
async def on_raw_message_delete(payload):
    native_update(payload,[payload.message_id],True)


@bot.listen()
async def on_raw_bulk_message_delete(payload):
    native_update(payload,payload.message_ids,True)


@bot.listen()
async def on_raw_reaction_clear(payload):
    native_update(payload,[payload.message_id])


@bot.listen()
async def on_raw_reaction_clear_emoji(payload):
    native_update(payload,[payload.message_id],emoji=payload.emoji)


@bot.listen()
async def on_raw_thread_delete(payload):
    if payload.guild_id==AUTHORIZED_GUILD_ID and payload.parent_id==int(FORUMS["kuronet"]):
        with database_connection() as db:
            g=Game(db,payload.guild_id)
            if enabled(g,"kuronet"):
                for (n,) in list(g.run("SELECT id FROM kn_posts WHERE g=? AND thread=? AND parent IS NULL",str(payload.thread_id))):
                    retire_content(g,n)


@bot.listen()
async def on_raw_reaction_add(payload):
    record_reaction(payload,True)


@bot.listen()
async def on_raw_reaction_remove(payload):
    record_reaction(payload,False)


@test_group.command(name="grille",description="Importer une copie des salaires en lecture seule, sans modifier la production")
@simulation
def copy_jobs(i):
    path = Path(DATABASE_PATH).resolve()
    require(path.is_file(),"Base indisponible.")
    db = sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)
    try:
        db.execute("PRAGMA query_only=ON")
        jobs = Game(db,i.g).get("emplois",{})
    finally:
        db.close()
    require(jobs,"Aucune grille configurée.")
    i.set(i.key[1],"emplois",jobs)
    return "Copie locale · "+json.dumps(jobs,ensure_ascii=False)


LAB_RELATIONS = {
    "suivre": ("abonnement", True), "ne_plus_suivre": ("abonnement", False),
    "bloquer": ("bloc", True), "debloquer": ("bloc", False),
    "masquer": ("sourdine", True), "afficher": ("sourdine", False),
}
LAB_TAGS = ("Actualités", "Vie quotidienne", "Palais officiel", "Tendances")
LAB_NET_ACTIONS = (
    "profil", "consulter", "profils", "valider_profil", "publier", "commenter",
    "modifier", "confirmer", "annuler", "valider", "refuser", "retirer", "fil",
    "voir", "reagir", "retirer_reaction", "tendances", "signaler", "signalements",
    "notifications", "boite", "attente", "suspendus", "rapprocher", "tags",
    "controle", "permissions", "supprimer_message", "supprimer_fil", "effacer_reactions",
    *LAB_RELATIONS,
)


SIM_PERMISSIONS = {
    "forum": ("send_messages",),
    "fil_public": ("send_messages","create_public_threads"),
    "fil_prive": ("send_messages","create_private_threads"),
    "commentaire": ("send_messages_in_threads",),
    "image": ("send_messages","embed_links"),
    "piece_jointe": ("send_messages","attach_files"),
    "historique": ("read_message_history",),
    "modifier": ("read_message_history",),
    "retirer": ("read_message_history",),
    "rapprocher": ("read_message_history",),
    "archiver_fil": ("manage_threads",),
    "supprimer_fil": ("manage_threads",),
    "tag_modere": ("manage_threads",),
    "supprimer_autrui": ("manage_messages",),
    "reaction_bot": ("read_message_history","add_reactions"),
}


def lab_access(g, module, *rights, operation="Accéder au forum"):
    require(g.get("actif:"+module, True), f"Module fictif {module} désactivé.")
    missing = g.get("manque:"+module, [])
    for right in ("view_channel", *rights):
        require(right not in missing, f"{operation} · permission simulée manquante · {right}")


def lab_media(fmt, size, authorized):
    if not fmt:
        return ""
    require(authorized, "Image non autorisée.")
    mime = "image/" + fmt.lower().replace("jpg", "jpeg")
    return media_url(SimpleNamespace(content_type=mime, size=size, url=f"simulation:{mime}:{size}"))


def lab_preview_choice(g, a, n, accept):
    lab_access(g, "kuronet")
    row = post(g, n, "aperçu")
    require(row["p"] == a["p"] and g.now() < row["stamp"]+120, "Aperçu expiré ou autre auteur.")
    if accept:
        interaction_allowed(g,a["p"],row)
        lab_access(g,"kuronet",operation="Confirmer la demande")
    state = "attente" if accept else "annulé"
    g.run("UPDATE kn_posts SET state=?2 WHERE g=?1 AND id=?3",state,n)
    return f"Demande nº {n} · {state}"


def lab_alerts(g, row, fail):
    sent = 0
    for (p,) in g.run("""SELECT k.p FROM kn_profiles k JOIN kn_edges e ON k.g=e.g AND e.p=k.p
            JOIN characters c ON c.persona=k.p AND c.guild_id=k.g WHERE k.g=? AND e.target=?
            AND e.kind='abonnement' AND k.notify=1 AND c.status='active'""",row["p"]):
        if blocked(g,p,row["p"]) or g.run(
                "SELECT 1 FROM kn_edges WHERE g=? AND p=? AND target=? AND kind='sourdine'",p,row["p"]).fetchone():
            continue
        if not fail:
            g.db.execute("INSERT OR IGNORE INTO lab_alerts VALUES(?,?)",(p,row["id"]))
        sent += 1
    if not sent:
        return "Aucune notification à envoyer."
    if sent==1:
        return "Une notification fictive "+("non livrée." if fail else "livrée.")
    return f"{sent} notifications fictives " + ("non livrées." if fail else "livrées.")


def lab_delivery(g, a, n, action, staff_mode, failure):
    recovery = action=="rapprocher"
    if recovery:
        require(staff_mode,"Modération requise.")
        lab_access(g,"kuronet","read_message_history",operation="Rapprocher un message")
        saved=g.db.execute("SELECT state FROM kn_posts WHERE id=? AND state IN ('envoi','retrait')",(n,)).fetchone()
        require(saved, "Aucune livraison suspendue.")
        remove=saved[0]=="retrait"
        row=post(g,n,saved[0])
        require(g.db.execute("SELECT 1 FROM lab_receipts WHERE id=? AND operation=?",(n,saved[0])).fetchone(),
                "Message simulé introuvable. Aucun renvoi.")
    else:
        remove=action=="retirer"
        row=post(g,n,"visible" if remove else "attente")
        require(staff_mode or (remove and row["p"]==a["p"]), "Tu dois être l’auteur de ce contenu ou disposer d’une habilitation de modération.")
        op="retirer" if remove else "modifier" if row["original"] else "commentaire" if row["parent"] else "forum"
        lab_access(g,"kuronet",*SIM_PERMISSIONS[op],operation=op)
        if not remove:
            if row["photo"]:
                lab_access(g,"kuronet","embed_links",operation="Diffuser une image")
            if row["tag"] in ("Palais officiel","Tendances"):
                if not row["original"]:
                    lab_access(g,"kuronet","manage_threads",operation="Appliquer un tag modéré")
                key="palais" if row["tag"]=="Palais officiel" else "staff"
                require(g.get(key+":"+row["p"],False),"Habilitation fictive retirée.")
            if g.get("controle",False):
                require(kn_target(g,row["alias"])["approved"], "Profil non validé.")
        claim_post(g,n,a["user_id"],remove)
        if failure!="avant":
            g.db.execute("INSERT INTO lab_receipts VALUES(?,?)",(n,"retrait" if remove else "envoi"))
        if failure in ("avant","apres"):
            return f"Interruption simulée nº {n} · aucun nouvel envoi automatique."
    original=row["original"]
    if remove:
        retire_content(g,n)
    elif original:
        post(g,original)
        g.run("UPDATE kn_posts SET body=?2,words=?3 WHERE g=?1 AND id=?4",row["body"],row["words"],original)
        g.run("UPDATE kn_posts SET state='révision' WHERE g=? AND id=?",n)
    else:
        thread=post(g,row["parent"])["thread"] if row["parent"] else f"fil-{n}"
        g.run("""UPDATE kn_posts SET state='visible',thread=?2,message=?3,stamp=?4
                 WHERE g=?1 AND id=?5""",thread,f"message-{n}",int(g.now()),n)
        if not row["parent"] and not recovery:
            return f"Publication nº {n} · {thread} · "+lab_alerts(g,row,failure=="notification")
    return f"Opération fictive nº {n} terminée sans envoi Discord."


@test_group.command(name="kuronet",description="KuroNet fictif · saisir le début d’une action pour filtrer les suggestions")
@simulation
def test_net(i, action:str, texte:app_commands.Range[str,1,1000]="", numero:int=None,
             pseudo:TestName="", mots:str="", photo:Literal["png","jpeg","webp","gif","pdf"]=None,
             description:app_commands.Range[str,1,150]="", taille:app_commands.Range[int,1,100000000]=1000,
             autorisee:bool=True, tag:TestName="", responsable:bool=None, palais:bool=None,
             activer:bool=True, abonnements:bool=False, panne:Literal["avant","apres","notification"]=None,
             robot:bool=False, emoji:TestName="♥"):
    action=action.strip().casefold()
    require(action in LAB_NET_ACTIONS,"Action inconnue. "+", ".join(LAB_NET_ACTIONS))
    lab_access(i,"kuronet")
    a=i.actor()
    p=a["p"]
    if action=="permissions":
        if palais is not None:
            i.set(p,"palais:"+p,palais)
        if responsable is not None:
            i.set(p,"staff:"+p,responsable)
        return "Palais "+("autorisé" if i.get("palais:"+p,False) else "non autorisé")+" · modération "+("active" if i.get("staff:"+p,False) else "inactive")
    strict=i.get("controle",False)
    staff_mode=responsable if responsable is not None else i.get("staff:"+p,not strict and action in ("valider","tendances"))
    if action=="controle":
        i.set(p,"controle",activer)
        return "Contrôle strict des profils et mandats "+("activé." if activer else "désactivé.")
    if action=="tags":
        return "Tags fictifs · "+", ".join(LAB_TAGS)
    if action=="profil":
        check_length("Biographie",texte,250)
        kn_profile(i,a,pseudo or a["name"],texte,lab_media(photo,taille,autorisee))
        return "Profil enregistré · en attente de validation." if strict else "Profil enregistré · parcours rapide."
    if action in ("profils","valider_profil"):
        require(staff_mode,"Modération fictive requise.")
        if not pseudo:
            require(action=="profils","Indique le pseudo.")
            return ", ".join(r[0] for r in i.run("SELECT alias FROM kn_profiles WHERE g=? AND approved=0")) or "Aucune demande."
        profile=kn_target(i,pseudo)
        if action=="valider_profil":
            require(profile["p"]!=p and not profile["approved"],"Validation indépendante requise.")
            i.active(profile["p"])
            i.run("UPDATE kn_profiles SET approved=1 WHERE g=? AND p=?",profile["p"])
            return "Profil approuvé."
        return f"{profile['alias']} · {profile['bio']} · {profile['image']}"
    if action=="consulter":
        profile=kn_target(i,pseudo)
        require(not blocked(i,p,profile["p"]) and (not strict or profile["approved"] or p==profile["p"]),"Profil indisponible.")
        return f"{profile['alias']} · {profile['bio']} · {profile['image']}"
    if action in ("publier","commenter","modifier"):
        if strict:
            require(i.run("SELECT 1 FROM kn_profiles WHERE g=? AND p=? AND approved=1",p).fetchone(),"Profil non validé.")
        original=None
        parent=numero if action=="commenter" else None
        require(action!="commenter" or (parent and not tag and not photo),"Indique la publication sans tag ni photo.")
        if action=="modifier":
            old=post(i,numero)
            require(old["p"]==p or staff_mode,"Auteur ou modération requis.")
            require(not photo and not old["photo"],"Retire puis recrée le post avec photo.")
            original,parent,tag=numero,old["parent"],old["tag"]
        op="modifier" if original else "commentaire" if parent else "forum"
        lab_access(i,"kuronet",*SIM_PERMISSIONS[op],operation=op)
        if not parent:
            forum=SimpleNamespace(available_tags=[SimpleNamespace(name=x) for x in LAB_TAGS],
                                  flags=SimpleNamespace(require_tag=i.get("tag_obligatoire",False)))
            check_tag(forum,tag)
        if tag=="Palais officiel":
            require(palais if palais is not None else i.get("palais:"+p,False),"Mandat du Palais requis.")
            i.set(p,"palais:"+p,True)
        if tag=="Tendances":
            require(staff_mode,"Modération requise pour Tendances.")
            i.set(p,"staff:"+p,True)
        row=kn_draft(i,a,secrets.token_hex(),texte,mots,tag,parent,lab_media(photo,taille,autorisee),description,original)
        n=row["id"]
        if original:
            i.run("UPDATE kn_posts SET alias=?2 WHERE g=?1 AND id=?3",old["alias"],n)
            row=post(i,n,"aperçu")
        return (f"Aperçu nº {n} · {tag} {row['photo']}\n"+kn_render(row),
                LabQuote(i,p,lambda g,b:lab_preview_choice(g,b,n,True),lambda g,b:lab_preview_choice(g,b,n,False)))
    if action in ("confirmer","annuler"):
        return lab_preview_choice(i,a,numero,action=="confirmer")
    if action in ("valider","retirer","rapprocher"):
        return lab_delivery(i,a,numero,action,staff_mode,panne)
    if action=="fil":
        return kn_feed(i,p,abonnements)
    if action=="voir":
        row=i.run("SELECT state FROM kn_posts WHERE g=? AND id=?",numero).fetchone()
        require(row,"Publication introuvable.")
        r=post(i,numero,row[0])
        require(staff_mode or r["p"]==p or row[0]=="visible","Contenu privé.")
        if r["state"]=="retrait":
            return "Retrait en cours. Contenu indisponible."
        if not staff_mode:
            interaction_allowed(i,p,r)
        status={"attente":"En attente de validation","envoi":"Livraison suspendue","aperçu":"Aperçu privé",
                "visible":"Publié","retrait":"Retrait en cours"}.get(r["state"],r["state"].capitalize())
        lines=[" · ".join(filter(None,(status,r["tag"]))),kn_render(r)]
        if row[0]=="visible":
            lines.extend(kn_render(x) for x in i.run("SELECT * FROM kn_posts WHERE g=? AND parent=? AND state='visible'",numero)
                         if not blocked(i,p,x["p"]))
        return "\n".join(lines)
    if action in ("attente","suspendus","signalements","refuser","tendances"):
        require(staff_mode,"Modération fictive requise.")
        if action=="tendances":
            return trend_text(i,p)
        if action=="signalements":
            return "\n".join(f"{r[0]} · {r[1]}" for r in i.run("SELECT id,reason FROM kn_flags WHERE g=?")) or "Aucun signalement."
        if action=="refuser":
            require(i.run("UPDATE kn_posts SET state='refusé' WHERE g=? AND id=? AND state='attente'",numero).rowcount)
            return "Refus enregistré."
        states=("attente","attente") if action=="attente" else ("envoi","retrait")
        return "\n".join(f"{r[0]} · {r[1]}" for r in i.run("SELECT id,state FROM kn_posts WHERE g=? AND state IN (?,?)",*states)) or "Aucune demande."
    if action in ("reagir","retirer_reaction","effacer_reactions","supprimer_message","supprimer_fil"):
        row=post(i,numero)
        root=row["parent"] or numero
        if action in ("reagir","retirer_reaction"):
            if robot:
                return "Réaction du bot ignorée."
            args=(root,str(a["user_id"]),f"{row['message']}/{emoji}")
            if action=="reagir":
                interaction_allowed(i,p,row)
                i.run("INSERT OR REPLACE INTO kn_hits VALUES(?,?,?,?,?)",*args,int(i.now()))
            else:
                i.run("DELETE FROM kn_hits WHERE g=? AND id=? AND uid=? AND emoji=?",*args)
        else:
            require(staff_mode,"Modération fictive requise.")
            if action=="effacer_reactions":
                lab_access(i,"kuronet","manage_messages",operation="Effacer les réactions")
            if action=="supprimer_fil":
                lab_access(i,"kuronet","manage_threads",operation="Supprimer un fil")
                retire_content(i,root)
            else:
                clear_native(i,row["message"],action=="supprimer_message")
    elif action=="signaler":
        interaction_allowed(i,p,post(i,numero))
        check_length("Motif",texte,350)
        require(texte.strip(),"Précise le motif du signalement.")
        require(i.run("INSERT OR IGNORE INTO kn_flags VALUES(?,?,?,?)",numero,p,texte).rowcount,"Déjà signalé.")
    elif action=="notifications":
        require(i.run("UPDATE kn_profiles SET notify=?2 WHERE g=?1 AND p=?3",activer,p).rowcount,"Crée ton profil.")
        return "Notifications fictives "+("activées." if activer else "désactivées.")
    elif action=="boite":
        return "\n".join(f"Nouvelle publication nº {n}" for n,author in i.db.execute(
            """SELECT id,kn_posts.p FROM lab_alerts JOIN kn_posts ON id=publication
               WHERE destinataire=? AND state='visible' ORDER BY id DESC""",(p,)) if not blocked(i,p,author)) or "Aucune notification."
    else:
        kind,add=LAB_RELATIONS[action]
        kn_link(i,p,kn_target(i,pseudo)["p"],kind,add)
    return f"{action} · simulation enregistrée."


@test_net.autocomplete("action")
async def lab_net_choices(interaction:discord.Interaction,current:str):
    return suggest(interaction,current,LAB_NET_ACTIONS)


CITY = ("location","vente","restaurant","menu","boutique","embauche","annonce","bus","train","taxi","stand","jeu")
CIVIL = ("proposition","decret","enquete","proces","casier","budget","depense")
MYSTERY = ("portail","prophetie","indice","secret","bestiaire","relique","eclipse")
FATE = ("reputation","succes","etat","anniversaire","courrier","colis")
COMMUNITY = ("scene","concours","parrainage","award")
EVENTS = ("panne de courant","pluie d’étoiles","disparition d’une statue","lettre anonyme",
          "bal impérial","boutique mystérieuse","journée sans pouvoirs")
KINDS = {"ville":CITY,"civique":CIVIL,"mysteres":MYSTERY,"destins":FATE,
         "vivante":("evenement",),"hrp":COMMUNITY}


def item(g,module,n):
    r = g.run("SELECT * FROM ext_items WHERE g=? AND module=? AND id=?",module,n).fetchone()
    require(r,"Référence introuvable.")
    return dict(r) | {"data":json.loads(r["data"])}


def elapsed(r,now):
    return bool(r["expires"] and now>=r["expires"])


def item_status(r,now):
    if elapsed(r,now) and r["state"] in ("actif","invitation","joué"):
        if r["kind"]=="evenement":
            return "Événement joué · Effet temporaire terminé"
        if r["kind"]=="eclipse":
            return "Éclipse expirée · Aucun effet actif"
        if r["state"]=="invitation":
            return "Invitation expirée"
        return "Durée écoulée · expiré"
    return r["state"]


def fresh(g,r):
    require(not elapsed(r,g.now()),"Cette opération a expiré.")
    require(r["state"]=="actif","Cette offre est fermée ou cette entrée n’est plus active.")


def change(g,r,state=None):
    g.run("UPDATE ext_items SET state=?2,data=?3 WHERE g=?1 AND id=?4",
          state or r["state"],json.dumps(r["data"]),r["id"])


def mark(g,n,p,kind,value="oui"):
    require(g.run("INSERT OR IGNORE INTO ext_actions VALUES(?,?,?,?,?,?)",n,p,kind,value,int(g.now())).rowcount,
            "Action déjà enregistrée.")


def marks(g,n,kind):
    return {r[0]:r[1] for r in g.run("SELECT p,value FROM ext_actions WHERE g=? AND id=? AND kind=?",n,kind)}


def new_item(g,a,module,kind,title,data,token,hours=0,state="actif"):
    require(kind in KINDS[module] and title.strip() and len(title)<=280)
    cur = g.run("""INSERT OR IGNORE INTO ext_items(g,module,kind,p,title,data,state,stamp,expires,token)
        VALUES(?,?,?,?,?,?,?,?,?,?)""",module,kind,a["p"],title,json.dumps(data),state,int(g.now()),
        int(g.now())+hours*3600 if hours else 0,str(token))
    require(cur.rowcount,"Doublon.")
    return cur.lastrowid


def target_persona(g,target):
    if isinstance(g,Sandbox):
        return g.actor(target)["p"]
    return g.player(target.id)["p"]


def city_offer(g,a,kind,title,price,stock,token):
    require(kind in CITY and 0<=price<=1000000 and 1<=stock<=10000)
    require(kind!="embauche" or price>0,"Précise la rémunération.")
    if kind=="vente":
        stock=1
    if kind=="location":
        require(stock<=4,"Quatre occupants maximum.")
        for row in g.run("""SELECT title FROM ext_items e WHERE g=? AND kind='location'
                AND (state='actif' OR EXISTS(SELECT 1 FROM ext_orders o WHERE o.g=e.g AND o.id=e.id AND o.state='payé'))"""):
            require(row[0].casefold()!=public_text(title).casefold(),"Chambre déjà proposée ou bail actif.")
    return new_item(g,a,"ville",kind,public_text(title),{"prix":price,"stock":stock},token)


def quote(g,a,n,qty):
    r = item(g,"ville",n)
    fresh(g,r)
    g.active(r["p"])
    require(a["p"]!=r["p"],"Tu ne peux pas acheter ta propre offre.")
    require(not blocked(g,r["p"],a["p"]),"Transaction indisponible en raison d’un blocage.")
    require(qty>=1,"Quantité positive requise.")
    require(qty<=r["data"]["stock"],"Stock insuffisant.")
    if r["kind"] in ("location","embauche"):
        require(qty==1 and not g.run("""SELECT 1 FROM ext_orders WHERE g=? AND id=? AND p=?
                AND state IN ('payé','candidature')""",n,a["p"]).fetchone(),"Accord déjà enregistré ou quantité invalide.")
    total = r["data"]["prix"]*qty
    require(total<=1000000000)
    return r,total


def purchase(g,a,n,qty,expected,token):
    g.lock()
    r,total = quote(g,a,n,qty)
    require(total==expected,"Devis périmé.")
    hiring = r["kind"]=="embauche"
    require(g.run("INSERT OR IGNORE INTO ext_orders VALUES(?,?,?,?,?,?,?,?,?)",str(token),n,a["p"],r["p"],
                  qty,total,"candidature" if hiring else "payé",int(g.now())).rowcount,"Déjà confirmé.")
    if hiring:
        return f"Candidature acceptée côté employé. Référence {token} à confirmer par l’employeur."
    if total:
        g.pay(a["p"],r["p"],total,f"achat-{token}",f"Offre {n}")
    r["data"]["stock"]-=qty
    change(g,r)
    g.audit(a["p"],f"Commande {token} offre {n} ×{qty} total {total}")
    extra=""
    if r["kind"]=="jeu":
        extra=f" · jet de fête {1+secrets.randbelow(6)}/6, sans gain financier"
        mark(g,n,a["p"],f"jeu-{token}",extra)
    if r["kind"]=="location":
        extra=" · bail actif"
    return f"Accord enregistré · référence {token} · {total} pièces. Aucun déplacement."+extra


def order_action(g,a,ref,action,confirm=False):
    row = g.run("SELECT * FROM ext_orders WHERE g=? AND token=?",ref).fetchone()
    require(row and row["seller"]==a["p"],"Réservé au vendeur concerné.")
    r = item(g,"ville",row["id"])
    hire = action=="remunerer"
    require(row["state"]!="remboursé","Cette commande a déjà été remboursée.")
    require(row["state"]==("candidature" if hire else "payé") and (hire or r["kind"]!="embauche"),DONE)
    if not confirm:
        return f"{action} · {ref} · {row['total']} pièces à verser · {r['title']}"
    if hire:
        fresh(g,r)
        require(r["data"]["stock"]>0,"Aucune place disponible.")
        require(not blocked(g,a["p"],row["p"]),"Embauche indisponible.")
        now=int(g.now())
        require(g.run("""UPDATE players SET worked=?2 WHERE g=?1 AND p=?3 AND worked<=?4""",
                      now,row["p"],now-g.get("delai",3600)).rowcount,"Délai commun avec /travail en cours.")
        r["data"]["stock"]-=1
    else:
        r["data"]["stock"]+=row["qty"]
    if row["total"]:
        g.pay(a["p"],row["p"],row["total"],f"retour-{ref}",action)
    change(g,r)
    g.run("UPDATE ext_orders SET state=?2 WHERE g=?1 AND token=?3","rémunéré" if hire else "remboursé",ref)
    g.audit(a["p"],f"{action} {ref}")
    return "Versement enregistré."


def city_action(g,a,action,token,genre="",titre="",prix=0,stock=1,numero=0,quantite=1,reference=""):
    if action=="offrir":
        return f"Offre nº {city_offer(g,a,genre,titre,prix,stock,token)}"
    if action=="liste":
        rows=g.run("SELECT id,kind,title,data FROM ext_items WHERE g=? AND module='ville' AND state='actif' ORDER BY id DESC LIMIT 20")
        return "\n".join(f"{n} · {k} · {t} · {json.loads(d)['prix']} pièces · reste {json.loads(d)['stock']}" for n,k,t,d in rows) or "Aucune offre."
    if action=="commandes":
        rows=g.run("SELECT token,id,qty,total,state FROM ext_orders WHERE g=?1 AND (p=?2 OR seller=?2) ORDER BY rowid DESC LIMIT 20",a["p"])
        return "\n".join(" · ".join(map(str,row)) for row in rows) or "Aucune commande."
    if action=="quitter":
        r=item(g,"ville",numero)
        require(r["kind"]=="location" and g.run("""UPDATE ext_orders SET state='terminé'
                WHERE g=? AND id=? AND p=? AND state='payé'""",numero,a["p"]).rowcount,"Aucun bail actif.")
        r["data"]["stock"]+=1
        change(g,r)
        g.audit(a["p"],f"Fin de bail {numero}")
        return "Bail résilié sans transfert."
    if action=="fermer":
        r=item(g,"ville",numero)
        require(r["p"]==a["p"])
        change(g,r,"fermé")
        return "Offre fermée."
    if action=="devis":
        r,total=quote(g,a,numero,quantite)
        label="Rémunération proposée" if r["kind"]=="embauche" else "Total à payer"
        return (f"{r['kind']} · {r['title']} · {quantite} × {r['data']['prix']} · {label} {total} pièces",
                lambda db,actor: purchase(db,actor,numero,quantite,total,token))
    require(action in ("rembourser","remunerer"))
    return (order_action(g,a,reference,action),lambda db,actor:order_action(db,actor,reference,action,True))


@bot.tree.command(name="ville",description="Contrats, locations, menus, commerces, emplois et réservations")
async def city_command(interaction:discord.Interaction,
        action:Literal["offrir","liste","devis","commandes","rembourser","remunerer","fermer","quitter"],
        genre:Literal["location","vente","restaurant","menu","boutique","embauche","annonce","bus","train","taxi","stand","jeu"]=None,
        titre:app_commands.Range[str,1,200]="",prix:app_commands.Range[int,0,1000000]=0,
        stock:app_commands.Range[int,1,10000]=1,numero:int=0,quantite:app_commands.Range[int,1,10000]=1,reference:str=""):
    with extension(interaction,"ville") as (g,a):
        result=city_action(g,a,action,interaction.id,genre,titre,prix,stock,numero,quantite,reference)
    if isinstance(result,tuple):
        return await reply(interaction,result[0],view=PrivateDecision(interaction,a["p"],"ville",result[1]))
    await reply(interaction,result)


def treasury(g):
    return sum((1 if k=="budget" else -1)*json.loads(d)["montant"] for k,d in g.run(
        """SELECT kind,data FROM ext_items WHERE g=? AND module='civique' AND state='actif'
           AND kind IN ('budget','depense')"""))


def diary(g,p,action,text="",n=0):
    if action=="ecrire":
        require(text.strip() and len(text)<=1500)
        return f"Entrée nº {g.run('INSERT INTO ext_diary(g,p,body) VALUES(?,?,?)',p,text).lastrowid}"
    if action=="supprimer":
        require(g.run("DELETE FROM ext_diary WHERE g=? AND p=? AND id=?",p,n).rowcount)
        return "Entrée supprimée."
    return "\n\n".join(f"{r[0]} · {r[1]}" for r in g.run(
        "SELECT id,body FROM ext_diary WHERE g=? AND p=? ORDER BY id",p)) or "Journal vide."


@bot.tree.command(name="intime",description="Journal Destins réservé à l’auteur, sans publication")
async def personal(interaction:discord.Interaction,action:Literal["ecrire","exporter","supprimer"],
                   texte:app_commands.Range[str,1,1500]="",numero:int=0):
    with extension(interaction,"destins") as (g,a):
        result=diary(g,a["p"],action,texte,numero)
    if action=="exporter":
        return await reply(interaction,"Export privé",file=discord.File(io.BytesIO(result.encode()),filename="journal.txt"))
    await reply(interaction,result)


def paris_date(ts):
    try:
        return datetime.fromtimestamp(ts,zone("Europe/Paris"))
    except Refus:
        # Règles UE modernes pour les événements si tzdata manque sous Windows.
        from datetime import timedelta
        utc=datetime.fromtimestamp(ts,timezone.utc)
        def last_sunday(month):
            end=datetime(utc.year,month,31,1,tzinfo=timezone.utc)
            return end-timedelta(days=(end.weekday()+1)%7)
        offset=2 if last_sunday(3)<=utc<last_sunday(10) else 1
        return utc.astimezone(timezone(timedelta(hours=offset)))


def weekly(g):
    g.lock()
    date=paris_date(g.now())
    week=date.strftime("%G-%V")
    token="semaine-"+week
    found=g.run("SELECT id FROM ext_items WHERE g=? AND token=?",token).fetchone()
    if found:
        return found[0]
    prev=g.run("SELECT title FROM ext_items WHERE g=? AND module='vivante' ORDER BY id DESC LIMIT 1").fetchone()
    title=secrets.choice([x for x in EVENTS if not prev or x!=prev[0]])
    return new_item(g,{"p":"système"},"vivante","evenement",title,
        {"date":date.strftime("%d/%m/%Y %H:%M Europe/Paris"),"heures":24},token,state="proposition")


async def weekly_loop():
    while not bot.is_closed():
        try:
            with database_connection() as db:
                g=Game(db,AUTHORIZED_GUILD_ID)
                if enabled(g,"vivante"):
                    weekly(g)
        except sqlite3.Error:
            logger.warning("Préparation hebdomadaire indisponible.")
        await asyncio.sleep(3600)


@bot.listen()
async def on_ready():
    task=getattr(bot,"weekly_task",None)
    if not task or task.done():
        bot.weekly_task=asyncio.create_task(weekly_loop())


def event_preview(r):
    d=r["data"]
    return (f"Projet nº {r['id']} · {r['state']} · {d['date']}\n"
            f"Et si KUROBIKA connaissait cet événement — {r['title']} ? Participation libre.\n"
            "Illustration avant · place du marché au crépuscule, habitants dans leur routine.\n"
            f"Illustration après · même cadrage, traces possibles de {r['title']}, "
            f"travaux envisagés · {d.get('suite','à décider en scène')}.")


def module_create(g,a,module,kind,title,text,target,amount,hours,token,admin,official,quest):
    p=a["p"]
    require(kind in KINDS[module],"Genre manquant ou incompatible.")
    require(1<=hours<=8760 and 0<=amount<=1000000000)
    if target:
        g.active(target)
        require(target!=p and not blocked(g,p,target),"Destinataire indisponible.")
    data={"cible":target,"note":text,"montant":amount,"heures":hours}
    state="actif"
    if module=="civique":
        if kind=="casier":
            require(official and target,"Personnel habilité et cible requis.")
        elif kind in ("decret","budget","depense"):
            require(admin or official)
            require(kind=="decret" or amount>0)
            state="proposition"
        elif kind in ("proces","enquete"):
            require(official,"Habilitation civique requise.")
            if kind=="proces":
                require(target,"Indique la défense.")
                data["juge"]=p
    elif module=="mysteres":
        if kind=="portail":
            require(text.strip(),"Indique une condition de retour.")
        if quest:
            require(quest in QUESTS)
            data["quete"]=quest
        state="proposition"
    elif module=="destins":
        if kind in ("reputation","succes"):
            require(target and text.strip(),"Fait justificatif et personnage requis.")
            if kind=="reputation":
                data["faction"]=title.strip().casefold()
            state="proposition"
        if kind in ("colis","courrier"):
            require(target)
            state="invitation"
        if kind=="anniversaire":
            try:
                datetime.strptime(title+"/2000","%d/%m/%Y")
                data["alias"]=public_text(a["name"])
            except ValueError:
                raise Refus("Indique une date fictive JJ/MM.")
    elif module=="hrp":
        if kind in ("scene","award","parrainage"):
            require(target,"Indique le participant invité.")
            state="invitation"
            data["participants"]=[p,target]
        if kind=="concours":
            require(text.strip(),"Crédits obligatoires.")
            data["note"]=public_text(text)
    if kind not in ("casier","colis","courrier","etat","reputation","succes","secret","indice","prophetie"):
        title=public_text(title)
    timed=kind in ("proposition","scene","award","concours","parrainage","colis","courrier")
    n=new_item(g,a,module,kind,title,data,token,hours if timed else 0,state)
    if "participants" in data:
        mark(g,n,p,"accord")
    return f"nº {n} · {state}"


def readable(g,r,p,admin,official):
    d,k=r["data"],r["kind"]
    own=p==r["p"]
    target=p==d.get("cible")
    if k=="casier":
        return official or target
    if k=="etat":
        return own
    if k=="anniversaire":
        return own or (r["state"]=="actif" and not blocked(g,r["p"],p))
    if k in ("courrier","colis","parrainage"):
        return (own or target) and not blocked(g,r["p"],d["cible"])
    if k in ("reputation","succes"):
        return own or target or admin
    if r["state"] in ("invitation","refusé"):
        return p in d.get("participants",[])
    if r["state"]=="proposition":
        return own or admin or (official and r["module"]=="civique")
    if k in ("secret","indice","prophetie"):
        return own or admin or p in marks(g,r["id"],"déblocage")
    return True


def module_list(g,module,p,admin,official):
    lines=[]
    for n, in g.run("SELECT id FROM ext_items WHERE g=? AND module=? ORDER BY id DESC",module):
        r=item(g,module,n)
        if readable(g,r,p,admin,official):
            status=item_status(r,g.now())
            lines.append(f"{n} · {r['kind']} · {status} · {r['title']}")
        if len(lines)==20:
            break
    return "\n".join(lines) or "Aucune entrée accessible."


def approve_item(g,r,p,admin,official):
    k,d=r["kind"],r["data"]
    require(r["state"]=="proposition",DONE)
    require(p!=r["p"],"Cette opération nécessite une validation indépendante.")
    require(official if k=="decret" else admin,"Approbation habilitée requise.")
    if k=="depense":
        require(treasury(g)>=d["montant"],"Budget insuffisant.")
    if k in ("relique","succes"):
        for title,raw in g.run("SELECT title,data FROM ext_items WHERE g=? AND kind=? AND state='actif'",k):
            if unicodedata.normalize("NFKC",title).casefold()==unicodedata.normalize("NFKC",r["title"]).casefold():
                require(k=="succes" and json.loads(raw)["cible"]!=d["cible"],"Déjà attribué.")
        if k=="relique":
            d["titulaire"]=r["p"]
            mark(g,r["id"],r["p"],"possession-0",r["p"])
            d["version"]=0
    mark(g,r["id"],p,"validation")
    if k in ("portail","eclipse"):
        g.run("UPDATE ext_items SET expires=?2 WHERE g=?1 AND id=?3",int(g.now())+3600*d["heures"],r["id"])
    change(g,r,"validé" if k=="evenement" else "actif")
    return "Validation enregistrée."


def module_action(g,a,module,action,token,genre="",titre="",texte="",numero=0,cible=None,
                  montant=0,heures=168,admin=False,official=False,quete=None):
    g.lock()
    p=a["p"]
    if action=="liste":
        return module_list(g,module,p,admin,official)
    if action=="creer":
        require(module!="vivante")
        return module_create(g,a,module,genre,titre,texte,cible,montant,heures,token,admin,official,quete)
    if module=="vivante" and action=="preparer":
        require(admin,"Responsable requis.")
        return event_preview(item(g,module,weekly(g)))
    if module=="civique" and action=="bilan":
        return f"Trésorerie RP disponible · {treasury(g)} pièces comptables."
    if module=="hrp" and action=="ressources":
        entries=[f"{label} · <#{g.get('hrp:'+label)}>" for label in HRP_LINKS if g.get("hrp:"+label)]
        return "\n".join(entries) or "Aucune ressource vérifiée."
    if module=="hrp" and action=="situation":
        return secrets.choice(list(PREVIEW["lieux"]))+" · "+secrets.choice(EVENTS)
    if module=="hrp" and action=="statistiques":
        month=paris_date(g.now()).strftime("%Y-%m")
        counts={}
        for k,t in g.run("SELECT kind,stamp FROM ext_items WHERE g=? AND module='hrp' AND state='actif'"):
            if paris_date(t).strftime("%Y-%m")==month:
                counts[k]=counts.get(k,0)+1
        labels={"award":"🏆 Awards","concours":"🎨 Concours","parrainage":"🤝 Parrainages","scene":"🎭 Scènes"}
        return f"📊 Statistiques communautaires · {month}\n"+"\n".join(
            f"{label} · {counts.get(key,0)}" for key,label in labels.items())
    r=item(g,module,numero)
    k,d,own=r["kind"],r["data"],r["p"]==p
    if action=="valider":
        return approve_item(g,r,p,admin,official)
    if action=="debloquer" and module=="mysteres":
        fresh(g,r)
        require(admin and cible,"Responsable et destinataire requis.")
        if d.get("quete"):
            require(g.run("SELECT 1 FROM missions WHERE g=? AND p=? AND q=? AND state='validée'",
                    cible,d["quete"]).fetchone(),"Quête préalable non validée.")
        mark(g,numero,cible,"déblocage")
        return "Accès narratif privé débloqué."
    require(readable(g,r,p,admin,official),"Entrée confidentielle.")
    if action=="voir":
        now=g.now()
        result=f"{k} · {r['title']} · {item_status(r,now)}"
        if r["expires"]:
            result+=f" · {duration(r['expires']-now)}"
        if k in ("proposition","scene","award","concours"):
            votes=list(marks(g,numero,"vote").values())
            result+=f" · consultatif · oui {votes.count('oui')} / non {votes.count('non')}"
        if k=="anniversaire":
            result+=" · "+d.get("alias","Inscription volontaire")
        if k in ("casier","etat","reputation","succes","secret","indice","prophetie","bestiaire","portail","courrier","concours") or (k=="colis" and (own or r["state"]=="accepté")):
            result+="\n"+d["note"]
        if k=="enquete":
            result+="\n"+marks(g,numero,"piste").get(p,"")
        if k=="proces":
            result+=f" · juge nommé · {len(marks(g,numero,'témoin'))} témoins · "+d.get("verdict","en cours")
            if own or d["cible"]==p:
                result+="\n"+"\n".join(marks(g,numero,"témoin").values())+"\n"+d.get("defense","")
        if k=="relique":
            result+="\n"+" → ".join(x[0][:8] for x in g.run("""SELECT value FROM ext_actions
                      WHERE g=? AND id=? AND kind LIKE 'possession-%' ORDER BY rowid""",numero))
        if k=="evenement":
            if admin:
                result+="\n"+event_preview(dict(r,state=item_status(r,now)))
            if r["state"]=="joué" and not elapsed(r,now) and p in marks(g,numero,"choix"):
                result+="\nEffet volontaire actif · "+d.get("effet",r["title"])
            if r["state"]=="résolu":
                result+=f"\n{d['suite']} · {len(marks(g,numero,'travaux'))} contributions"
            result+="\n"+d.get("liens","")
        if k=="eclipse" and p in marks(g,numero,"participation") and not elapsed(r,now):
            result+="\nEffet volontaire · "+d["note"]
        if k=="reputation" and (admin or d["cible"]==p):
            result+="\n"+marks(g,numero,"recours").get(d["cible"],"")
        if k=="relique" and d.get("titulaire")==p:
            result+=" · En ta possession" 
        if k in ("budget","depense"):
            result+=f" · {d['montant']} pièces"
        return result
    if action=="retirer" and k=="anniversaire" and own:
        change(g,r,"retiré")
        return "Inscription retirée."
    if action=="reexaminer" and k=="reputation" and admin:
        require(r["state"]=="contesté" and p!=d["cible"] and texte in ("maintenir","annuler"))
        change(g,r,"actif" if texte=="maintenir" else "annulé")
        return "Recours traité."
    if action=="recuperer" and k=="etat" and own:
        change(g,r,"rétabli")
        return "Récupération volontaire enregistrée."
    if action=="retour" and k=="portail":
        require(p in marks(g,numero,"participation") and (g.now()>=r["expires"] or p in marks(g,numero,"retour")))
        mark(g,numero,p,"sortie")
        return "Retour narratif enregistré."
    if action in ("inviter","accepter","refuser") and elapsed(r,g.now()):
        raise Refus("Cette invitation a expiré.")
    if action=="inviter" and k=="scene":
        require(own and cible and r["state"]=="invitation" and cible not in d["participants"]
                and not blocked(g,p,cible) and g.now()<r["expires"])
        d["participants"].append(cible)
        change(g,r)
        return "Invitation ajoutée."
    if action in ("accepter","refuser"):
        require(r["state"]=="invitation",DONE)
        require(not own,"L’expéditeur ne peut pas répondre à sa propre invitation.")
        require(not blocked(g,r["p"],p),"Invitation indisponible.")
        require(p not in marks(g,numero,"accord"),DONE)
        if action=="refuser":
            change(g,r,"refusé")
            return "Invitation refusée."
        mark(g,numero,p,"accord")
        if set(d.get("participants",[p]))<=set(marks(g,numero,"accord")):
            change(g,r,"accepté" if k in ("colis","courrier") else "actif")
        return "Accord enregistré."
    if k=="evenement":
        if action=="lier":
            require(admin and r["state"] in ("validé","joué","résolu"))
            require(enabled(g,"kuronet"))
            scene=post(g,montant)
            require(not scene["parent"] and scene["thread"])
            d["liens"]=(f"Scène publique KuroNet nº {montant} · faction {public_text(titre)}"
                        f" · chapitre {public_text(texte)}")
            change(g,r)
            return "Conséquence reliée à la scène publique."
        require(action in ("jouer","resoudre","participer","reconstruire"))
        if action=="jouer":
            require(admin and r["state"]=="validé" and 1<=heures<=168)
            g.run("UPDATE ext_items SET expires=?2 WHERE g=?1 AND id=?3",int(g.now())+heures*3600,numero)
            d["effet"]=public_text(texte) if texte else r["title"]
            change(g,r,"joué")
        elif action=="resoudre":
            require(admin and r["state"]=="joué" and texte.strip())
            d["suite"]=public_text(texte)
            change(g,r,"résolu")
        elif action=="reconstruire":
            require(r["state"]=="résolu","L’événement doit être résolu avant la reconstruction.")
            mark(g,numero,p,"travaux",public_text(texte))
        else:
            require(r["state"]=="joué" and not elapsed(r,g.now()),"Cet événement ne prend plus de participants.")
            mark(g,numero,p,"choix",public_text(texte))
        return "Étape enregistrée. Aucun salon modifié."
    fresh(g,r)
    if action=="voter" and k in ("proposition","scene","award","concours"):
        require(texte in ("oui","non"),"Vote invalide. Choisis oui ou non.")
        mark(g,numero,p,"vote",texte)
    elif action=="piste" and k=="enquete" and official and cible:
        mark(g,numero,cible,"piste",texte)
    elif action=="temoigner" and k=="proces" and not own and p!=d["cible"]:
        mark(g,numero,p,"témoin",texte)
    elif action=="defense" and k=="proces" and p==d["cible"]:
        d["defense"]=texte
        change(g,r)
    elif action=="verdict" and k=="proces" and own and official:
        d["verdict"]=public_text(texte)
        change(g,r,"clos")
    elif action=="autoriser_retour" and k=="portail" and admin and cible:
        mark(g,numero,cible,"retour")
    elif action=="participer" and k in ("portail","eclipse"):
        mark(g,numero,p,"participation")
    elif action=="transmettre" and k=="relique" and d.get("titulaire")==p and cible:
        require(not blocked(g,p,cible),"Interaction bloquée.")
        d["titulaire"]=cible
        d["version"]+=1
        mark(g,numero,p,f"possession-{d['version']}",cible)
        change(g,r)
    elif action=="contester" and k=="reputation" and d["cible"]==p:
        mark(g,numero,p,"recours",texte)
        change(g,r,"contesté")
    else:
        raise Refus(f"Cette action ne peut pas être effectuée sur cette entrée ({k}) par le personnage sélectionné.")
    return "Action enregistrée."


HRP_LINKS=("galerie","sondages","recherche de rp")


@bot.tree.command(name="lier_hrp",description="Vérifier et référencer un salon HRP existant sans le modifier")
@app_commands.default_permissions(manage_guild=True)
@app_commands.checks.has_permissions(manage_guild=True)
async def link_hrp(interaction:discord.Interaction,usage:Literal["galerie","sondages","recherche de rp"],
                   salon:discord.TextChannel|discord.ForumChannel,identifiant:str):
    require(str(salon.id)==identifiant and salon.guild.id==interaction.guild_id
            and re.sub(r"[^a-z]+"," ",salon.name.casefold()).strip()==usage,
            "Identifiant, nom du salon ou serveur incompatible.")
    require(salon.permissions_for(interaction.guild.me).view_channel and salon.permissions_for(interaction.user).view_channel,
            "Permission manquante · Voir le salon.")
    with extension(interaction,"hrp") as (g,a):
        g.set(interaction.user.id,"hrp:"+usage,identifiant)
    await reply(interaction,"Lien enregistré. Aucune modification du salon.")


MODULE_ACTIONS={
    "civique":("creer","valider","bilan","voter","piste","temoigner","defense","verdict"),
    "mysteres":("creer","valider","debloquer","participer","autoriser_retour","retour","transmettre"),
    "destins":("creer","valider","contester","recuperer","accepter","refuser","retirer","reexaminer"),
    "vivante":("preparer","valider","jouer","participer","resoudre","reconstruire","lier"),
    "hrp":("creer","inviter","accepter","refuser","voter","situation","statistiques","ressources"),
}


def register_module(module):
    async def command(interaction:discord.Interaction,action:str,genre:str=None,
                      titre:app_commands.Range[str,1,200]="",texte:app_commands.Range[str,1,800]="",
                      numero:int=0,cible:discord.Member=None,montant:app_commands.Range[int,0,1000000000]=0,
                      heures:app_commands.Range[int,1,8760]=168,quete:Literal["cle","chemin","rubans"]=None):
        with extension(interaction,module) as (g,a):
            target=target_persona(g,cible) if cible else None
            result=module_action(g,a,module,action,interaction.id,genre,titre,texte,numero,target,
                                 montant,heures,staff(interaction),delegated(g,interaction,module),quete)
        await reply(interaction,result)
    command.__annotations__["action"]=Literal[("liste","voir")+MODULE_ACTIONS[module]]
    command.__annotations__["genre"]=Literal[KINDS[module]]
    bot.tree.command(name=module,description=f"Consulter et gérer le module {module} en privé")(command)


for module_name in MODULE_ACTIONS:
    register_module(module_name)


class LabQuote(ConfirmationView):
    def __init__(self,lab,p,apply,cancel=None):
        self.cancel=cancel
        super().__init__(timeout=120)
        self.lab,self.p,self.apply=lab,p,apply
        self.done=False
        self.until=time.monotonic()+120
        self.expires=lab.now()+120

    async def finish(self,i,accept):
        start=time.perf_counter()
        success=False
        try:
            require(owner_key(i)==self.lab.key and current_lab(self.lab.key) is self.lab,STALE)
            require(not self.done,DONE)
            self.done=True
            with self.lab.db:
                self.lab.lock()
                require(time.monotonic()<self.until and self.lab.now()<self.expires,EXPIRED)
                a=self.lab.actor()
                require(a["p"]==self.p,SWITCHED)
                if accept and self.cancel is None:
                    lab_access(self.lab,"ville")
                op=self.apply if accept else self.cancel
                result=op(self.lab,a) if op else "Devis annulé."
            success=True
            self.lab.touch()
        except Refus as exc:
            result=str(exc)
        except Exception as exc:
            result=incident(exc)
        button_metric(self.lab,"confirmation",start,result,success)
        await finish_view(self,i,result,self.lab)

    @discord.ui.button(label="Confirmer",style=discord.ButtonStyle.success)
    async def yes(self,i,button):
        await self.finish(i,True)

    @discord.ui.button(label="Annuler")
    async def no(self,i,button):
        await self.finish(i,False)


LAB_RESTART = object()
LAB_CHANNELS = {"galerie": "101", "sondages": "102", "recherche de rp": "103"}
LAB_SYSTEM = ("verifier_permission","diagnostic","rapport","expiration_paiement","modules","activer","desactiver","permission","tag_obligatoire","redemarrer",
              "concurrence","unicite","lieux","acces","roles","moderation","salon_supprime",
              "hors_zone","expiration","nouvelle_fiche","archives","configuration","routage")


def lab_restart(old):
    # Reconstituer la base comme au démarrage sans toucher au processus Discord.
    fresh=Sandbox(old.key)
    try:
        old.db.backup(fresh.db)
        with fresh.db:
            migrate(fresh.db)
            fresh.metrics=old.metrics.copy()
            fresh.selected=old.selected
            fresh.audit(old.key[1],"Reprise simulée")
    except Exception:
        fresh.db.close()
        raise
    stop_lab(old.key,old)
    labs[old.key]=fresh
    fresh.touch()


def lab_race(kind):
    """Deux connexions réelles sur un volume SQLite en mémoire propre à ce scénario."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from contextlib import closing

    require(kind in ("creation","paiement","deplacement","stock","double_clic"),
            "Genre attendu — creation, paiement, deplacement, stock ou double_clic.")
    uri="file:/roletest-"+secrets.token_hex(16)+"?vfs=memdb"
    def connection():
        db=sqlite3.connect(uri,uri=True,timeout=1)
        db.row_factory=sqlite3.Row
        return db

    barrier=Barrier(2)
    with closing(connection()) as base:
        with base:
            base.execute("""CREATE TABLE characters(guild_id INTEGER,user_id INTEGER,
                name TEXT,profile_data TEXT,status TEXT,PRIMARY KEY(guild_id,user_id))""")
            migrate(base)
            g=Game(base,1)
            for uid in (1,2,3):
                g.run("INSERT INTO characters(guild_id,user_id,name,profile_data,status) VALUES(?,?,?,'{}','active')",uid,str(uid))
            a,b,c=[g.player(x) for x in (1,2,3)]
            g.credit(a["p"],100)
            g.credit(b["p"],100)
            n=city_offer(g,c,"train","Billet",60,1,"offre")

        def attempt(uid):
            with closing(connection()) as db:
                game=Game(db,1)
                barrier.wait(timeout=2)
                try:
                    with db:
                        if kind=="creation":
                            require(reserve(db,1,4),"Une fiche existe déjà.")
                            game.run("INSERT INTO characters(guild_id,user_id,name,status) VALUES(?,4,'Test','pending')")
                        elif kind=="deplacement":
                            game.move(a,list(PREVIEW["lieux"].values())[uid],uid)
                        elif kind=="stock":
                            purchase(game,game.player(uid),n,1,60,uid)
                        else:
                            duplicate=kind=="double_clic"
                            game.pay(a["p"],b["p"],20 if duplicate else 60,"unique" if duplicate else uid,"")
                    return "validé"
                except Refus as exc:
                    return str(exc)

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes=list(pool.map(attempt,(1,2)))
        actual = {
            "creation":base.execute("SELECT COUNT(*) FROM characters WHERE user_id=4").fetchone()[0],
            "deplacement":g.player(1)["version"],
            "stock":g.player(3)["money"],
            "paiement":g.player(1)["money"],
            "double_clic":g.player(1)["money"],
        }[kind]
        expected={"creation":1,"deplacement":1,"stock":60,"paiement":40,"double_clic":80}[kind]
        require(outcomes.count("validé")==1 and actual==expected,"Résultat concurrent inattendu.")
        return f"{kind} · une validation sur deux · contrôle {actual}/{expected} · "+" / ".join(outcomes)


def lab_system(i,action,genre,titre,texte,personnage,activer):
    if action=="verifier_permission":
        require(genre in SIM_PERMISSIONS,"Choisis une opération · "+", ".join(SIM_PERMISSIONS))
        lab_access(i,"kuronet",*SIM_PERMISSIONS[genre],operation=genre)
        return f"{genre} · permissions simulées suffisantes."
    if action=="expiration_paiement":
        require(texte.isdecimal() and len(texte)<=3 and 1<=int(texte)<=900,"Indique 1 à 900 secondes dans texte.")
        i.set(i.key[1],action,int(texte))
        return f"Validité des prochains paiements · {duration(int(texte))}"
    if action=="modules":
        return "\n".join(f"{m} · {'actif' if i.get('actif:'+m,True) else 'inactif'} · permissions manquantes  {', '.join(i.get('manque:'+m,[])) or 'aucune'}"
                         for m in FORUMS)
    if action in ("activer","desactiver","permission"):
        require(genre in FORUMS,"Indique le module dans genre.")
        if action=="permission":
            require(texte in ("view_channel","send_messages","send_messages_in_threads","manage_threads",
                              "embed_links","read_message_history","manage_messages","create_public_threads","create_private_threads",
                              "attach_files","add_reactions"),"Permission inconnue.")
            missing=set(i.get("manque:"+genre,[]))
            if activer:
                missing.discard(texte)
            else:
                missing.add(texte)
            i.set(i.key[1],"manque:"+genre,sorted(missing))
            return f"{genre} · {texte} · "+("rétablie" if activer else "retirée")
        i.set(i.key[1],"actif:"+genre,action=="activer")
        return f"{genre} · {action} · simulation uniquement."
    if action=="tag_obligatoire":
        i.set(i.key[1],action,activer)
        return f"Tag obligatoire · {activer}"
    if action=="redemarrer":
        return LAB_RESTART
    if action=="concurrence":
        return functools.partial(lab_race,genre)
    if action=="configuration":
        require(genre in ("fiches","reception","annonces","suppressions",*PREVIEW["ressources"]),
                "Choisis fiches, reception, annonces, suppressions, carte, calendrier, missions ou registre.")
        require(not activer or (titre.strip() and not titre.isdecimal()),"Utilise un nom fictif, sans identifiant Discord.")
        i.set(i.key[1],"routage:"+genre,titre if activer else None)
        return f"{genre} · destination simulée {titre if activer else 'retirée'}"
    if action=="routage":
        return "\n".join(f"{r[0][8:]} · {json.loads(r[1]) or 'retiré'}" for r in i.run(
            "SELECT k,v FROM settings WHERE g=? AND k LIKE 'routage:%'")) or "Aucune destination fictive."
    if action=="lieux":
        return "\n".join(x for x,c in PREVIEW["lieux"].items() if not i.get("absent:"+c,False))
    if action=="hors_zone":
        require(genre in (*FORUMS,"hopital","ancien","ressource"),"Choisis un forum, hopital, ancien ou ressource.")
        cid=FORUMS.get(genre,"0")
        require(not tracks_position(i.g,SimpleNamespace(id=int(cid))))
        return f"{genre} et ses fils · hors déplacement, aucun avertissement."
    if action=="moderation":
        require(genre in ("off","avertir","supprimer"))
        i.set(i.key[1],"moderation",genre)
        return f"Modération simulée · {genre}"
    if action in ("acces","salon_supprime"):
        cid=PREVIEW["lieux"].get(titre)
        require(cid,"Indique un des huit lieux dans titre.")
        if action=="acces":
            i.set(i.key[1],"roles:"+cid,[r.strip() for r in texte.split(",") if r.strip()])
        else:
            i.set(i.key[1],"absent:"+cid,activer)
        return f"{titre} · configuration simulée enregistrée."
    if action=="roles":
        target=i.actor(personnage)
        i.set(i.key[1],"membre:"+target["p"],[r.strip() for r in texte.split(",") if r.strip()])
        return "Rôles fictifs uniquement."
    if action=="expiration":
        require(texte.isdecimal() and len(texte)<=6,"Indique la durée d’inactivité en secondes dans texte.")
        witness=Sandbox(i.key)
        witness_key=object()
        labs[witness_key]=witness
        try:
            witness.touch()
            witness.until-=int(texte)
            expired=current_lab(witness_key) is None
            return "Session témoin expirée." if expired else "Session témoin encore active."
        finally:
            stop_lab(witness_key,witness)
    if action in ("unicite","nouvelle_fiche","archives"):
        row=i.db.execute("SELECT * FROM characters WHERE name=?",((personnage or "").strip().casefold(),)).fetchone()
        require(row,"Indique un personnage fictif existant.")
        uid=row["user_id"]
        if action=="archives":
            return "\n".join(f"{r[0]} · {r[1]}" for r in i.run(
                "SELECT name,status FROM archives WHERE guild_id=?1 AND user_id=?2 UNION ALL "
                "SELECT name,status FROM characters WHERE guild_id=?1 AND user_id=?2 AND status IN ('archived','deceased')",uid)) or "Aucune archive."
        if action=="unicite":
            i.db.execute("SAVEPOINT unique_test")
            try:
                allowed=reserve(i.db,int(i.g),uid)
            finally:
                i.db.execute("ROLLBACK TO unique_test")
                i.db.execute("RELEASE unique_test")
            return "Création autorisée après archivage." if allowed else "Deuxième fiche refusée."
        name=titre.strip().casefold()
        require(0<len(name)<=40 and not i.db.execute("SELECT 1 FROM characters WHERE name=?",(name,)).fetchone())
        require(row["status"]=="archived" and reserve(i.db,int(i.g),uid),"Archive la fiche fictive précédente.")
        i.run("""INSERT INTO characters(guild_id,user_id,name,age,race,job,profile_data)
                 VALUES(?,?,?,25,'Fictif','Garde',?)""",uid,name,json.dumps({"daily_life":"Métier / Études : Garde"}))
        i.selected=uid
        i.actor()
        return f"{name} · nouvelle identité fictive, aucun droit hérité."
    raise Refus("Actions de simulation · "+", ".join(LAB_SYSTEM))


@test_group.command(name="module",description="Simuler un module ou tester le système dans une base isolée")
@simulation
def lab_module(i,module:Literal["ville","civique","mysteres","destins","vivante","hrp","systeme"],action:str,
               genre:str="",titre:str="",texte:str="",numero:int=0,personnage:TestName=None,
               montant:int=0,heures:int=168,stock:int=1,quantite:int=1,reference:str="",
               responsable:bool=False,quete:Literal["cle","chemin","rubans"]=None,activer:bool=True,
               habilite:bool=None,page:app_commands.Range[int,1,100000]=1):
    action=action.strip().casefold()
    if module=="systeme":
        if action in ("diagnostic","rapport"):
            return dashboard(i,page if action=="rapport" else None)
        return lab_system(i,action,genre,titre,texte,personnage,activer)
    lab_access(i,module)
    a=i.actor()
    if module=="hrp" and action=="lier_hrp":
        require(responsable and genre in LAB_CHANNELS and LAB_CHANNELS[genre]==reference
                and titre.strip().casefold()==genre,"Nom, habilitation ou identifiant fictif incompatible.")
        i.set(a["p"],"hrp:"+genre,reference)
        return "Ressource simulée reliée."
    if module=="hrp" and action=="ressources":
        return "\n".join(f"{name} · {i.get('hrp:'+name,'non relié')}" for name in LAB_CHANNELS)
    if action=="lier":
        lab_access(i,"kuronet")
    token=secrets.token_hex(8)
    if module=="ville":
        result=city_action(i,a,action,token,genre,titre,montant,stock,numero,quantite,reference)
        if isinstance(result,tuple):
            return result[0],LabQuote(i,a["p"],result[1])
        return result
    if module=="destins" and action in ("ecrire","exporter","supprimer"):
        return diary(i,a["p"],action,texte,numero)
    target=target_persona(i,personnage) if personnage else None
    return module_action(i,a,module,action,token,genre,titre,texte,numero,target,montant,heures,
                         responsable,responsable if habilite is None else habilite,quete)


def module_choices(module):
    actions={
        "systeme":LAB_SYSTEM,
        "ville":("liste","offrir","devis","commandes","rembourser","remunerer","quitter","fermer"),
        "hrp":("liste","voir","lier_hrp",*MODULE_ACTIONS["hrp"]),
        "destins":("liste","voir","ecrire","exporter","supprimer",*MODULE_ACTIONS["destins"]),
    }.get(module,("liste","voir",*MODULE_ACTIONS.get(module,())))
    return actions


def suggest(interaction,current,options):
    try:
        if not interaction.guild or interaction.user.id!=interaction.guild.owner_id:
            return []
        def norm(value):
            return "".join(ch for ch in unicodedata.normalize("NFKD",value.casefold()) if ch.isalnum())
        needle=norm(current or "")
        ranked=sorted((norm(x)!=needle,not norm(x).startswith(needle),idx,x)
                      for idx,x in enumerate(options) if needle in norm(x))
        return [app_commands.Choice(name=x,value=x) for *_,x in ranked[:25]]
    except Exception as exc:
        incident(exc)
        return []


@lab_module.autocomplete("action")
async def lab_module_actions(interaction:discord.Interaction,current:str):
    try:
        module=getattr(getattr(interaction,"namespace",None),"module","")
        return suggest(interaction,current,module_choices(module or ""))
    except Exception as exc:
        incident(exc)
        return []


@bot.tree.error
async def rp_error(interaction, error):
    cause = getattr(error, "original", error)
    if (interaction.data or {}).get("name") == "test":
        return await test_reply(interaction, str(cause) if isinstance(cause, Refus)
                                else incident(cause))
    if isinstance(cause, Refus):
        return await reply(interaction, str(cause))
    if isinstance(error, app_commands.CheckFailure):
        return await reply(interaction, "Permissions insuffisantes.")
    await reply(interaction,incident(cause))



@bot.tree.command(name="rp", description="Proposer une action RP (fiche obligatoire)")
@app_commands.describe(action="Ce que ton personnage tente de faire")
async def roleplay(interaction: discord.Interaction, action: str) -> None:
    if interaction.guild_id is None or interaction.channel is None:
        await interaction.response.send_message(
            "Les actions RP ne peuvent être envoyées que dans un serveur.",
            ephemeral=True,
        )
        return

    with database_connection() as connection:
        character = guard(Game(connection,interaction.guild_id),interaction.channel,interaction.user)

    embed = discord.Embed(
        description=action,
        color=discord.Color.green(),
    )
    embed.set_author(
        name=f"{character['name']} — {interaction.user.display_name}",
        icon_url=interaction.user.display_avatar.url,
    )
    await interaction.response.send_message(embed=embed, allowed_mentions=discord.AllowedMentions.none())


@bot.tree.command(
    name="configurer_rp",
    description="Activer le contrôle des fiches dans un salon texte ou forum",
)
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
@app_commands.checks.has_permissions(manage_guild=True)
@app_commands.describe(channel="Salon texte ou forum à contrôler")
async def configure_rp_channel(
    interaction: discord.Interaction,
    channel: discord.TextChannel | discord.ForumChannel = None, previsualiser: bool = False,
) -> None:
    if interaction.guild is None or interaction.guild_id is None:
        await interaction.response.send_message(
            "Cette commande doit être utilisée dans un serveur.",
            ephemeral=True,
        )
        return
    if previsualiser:
        preview = json.dumps(PREVIEW, ensure_ascii=False, indent=2)
        return await reply(interaction,preview)
    if channel is None:
        return await reply(interaction,"Indique un salon ou active la prévisualisation.")

    with database_connection() as connection:
        game = Game(connection,interaction.guild_id)
        require(not protected(channel) and not excluded(game,str(channel.id)), "Salon réservé hors RP.")
        game.audit(interaction.user.id,f"Ajout lieu {channel.id}")
        connection.execute(
            """
            INSERT OR IGNORE INTO rp_channels (guild_id, channel_id)
            VALUES (?, ?)
            """,
            (interaction.guild_id, channel.id),
        )

    await interaction.response.send_message(
        f"Lieu RP configuré : {channel.mention}.",
        ephemeral=True,
    )


@bot.tree.command(
    name="retirer_salon_rp",
    description="Désactiver le contrôle des fiches dans un salon ou forum",
)
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
@app_commands.checks.has_permissions(manage_guild=True)
@app_commands.describe(channel="Salon texte ou forum à retirer du contrôle RP")
async def remove_rp_channel(
    interaction: discord.Interaction,
    channel: discord.TextChannel | discord.ForumChannel,
) -> None:
    if interaction.guild_id is None:
        await interaction.response.send_message(
            "Cette commande doit être utilisée dans un serveur.",
            ephemeral=True,
        )
        return

    with database_connection() as connection:
        Game(connection,interaction.guild_id).audit(interaction.user.id,f"Retrait lieu {channel.id}")
        result = connection.execute(
            "DELETE FROM rp_channels WHERE guild_id = ? AND channel_id = ?",
            (interaction.guild_id, channel.id),
        )

    if result.rowcount == 0:
        await interaction.response.send_message(
            f"{channel.mention} n'était pas configuré comme salon RP.",
            ephemeral=True,
        )
        return

    await interaction.response.send_message(
        f"Le contrôle des fiches est désactivé dans {channel.mention}.",
        ephemeral=True,
    )


@bot.tree.command(
    name="configurer_salon_fiches",
    description="Choisir le salon où les nouvelles fiches seront publiées",
)
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
@app_commands.checks.has_permissions(manage_guild=True)
@app_commands.describe(channel="Salon texte ou forum pour publier les fiches")
async def configure_fiche_channel(
    interaction: discord.Interaction,
    channel: discord.TextChannel | discord.ForumChannel,
) -> None:
    if interaction.guild is None or interaction.guild_id is None:
        await interaction.response.send_message(
            "Cette commande doit être utilisée dans un serveur.",
            ephemeral=True,
        )
        return

    bot_member = interaction.guild.me
    if bot_member is None:
        await interaction.response.send_message(
            "Je ne peux pas vérifier mes permissions dans ce serveur.",
            ephemeral=True,
        )
        return

    permissions = channel.permissions_for(bot_member)
    if not permissions.send_messages or not permissions.attach_files:
        await interaction.response.send_message(
            "J'ai besoin des permissions « Envoyer des messages » et "
            "« Joindre des fichiers » dans ce salon.",
            ephemeral=True,
        )
        return
    if isinstance(channel, discord.ForumChannel) and (
        not permissions.create_public_threads
        or not permissions.send_messages_in_threads
        or not permissions.manage_threads
    ):
        await interaction.response.send_message(
            "J'ai besoin des permissions « Créer des fils publics » et "
            "« Envoyer des messages dans les fils » et « Gérer les fils » "
            "dans ce forum.",
            ephemeral=True,
        )
        return

    with database_connection() as connection:
        review_channel = connection.execute(
            "SELECT channel_id FROM fiche_review_channels WHERE guild_id = ?",
            (interaction.guild_id,),
        ).fetchone()
    if review_channel is not None and review_channel["channel_id"] == channel.id:
        await interaction.response.send_message(
            "Le salon final doit être différent du salon de réception des fiches "
            "en attente.",
            ephemeral=True,
        )
        return

    with database_connection() as connection:
        connection.execute(
            """
            INSERT INTO fiche_channels (guild_id, channel_id)
            VALUES (?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET channel_id = excluded.channel_id
            """,
            (interaction.guild_id, channel.id),
        )

    await interaction.response.send_message(
        f"Les nouvelles fiches seront publiées dans {channel.mention}, "
        "avec une mention de leur créateur.",
        ephemeral=True,
    )


@bot.tree.command(
    name="retirer_salon_fiches",
    description="Désactiver la publication automatique des fiches",
)
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
@app_commands.checks.has_permissions(manage_guild=True)
async def remove_fiche_channel(interaction: discord.Interaction) -> None:
    if interaction.guild_id is None:
        await interaction.response.send_message(
            "Cette commande doit être utilisée dans un serveur.",
            ephemeral=True,
        )
        return

    with database_connection() as connection:
        result = connection.execute(
            "DELETE FROM fiche_channels WHERE guild_id = ?",
            (interaction.guild_id,),
        )

    if result.rowcount == 0:
        await interaction.response.send_message(
            "Aucun salon de publication des fiches n'était configuré.",
            ephemeral=True,
        )
        return

    await interaction.response.send_message(
        "La publication automatique des fiches est désactivée.",
        ephemeral=True,
    )


@bot.tree.command(
    name="configurer_reception_fiches",
    description="Choisir le salon staff qui reçoit les fiches en attente",
)
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
@app_commands.checks.has_permissions(manage_guild=True)
@app_commands.describe(channel="Salon texte ou forum réservé aux fiches en attente")
async def configure_fiche_review_channel(
    interaction: discord.Interaction,
    channel: discord.TextChannel | discord.ForumChannel,
) -> None:
    if interaction.guild is None or interaction.guild_id is None:
        await interaction.response.send_message(
            "Cette commande doit être utilisée dans un serveur.",
            ephemeral=True,
        )
        return

    bot_member = interaction.guild.me
    if bot_member is None:
        await interaction.response.send_message(
            "Je ne peux pas vérifier mes permissions dans ce serveur.",
            ephemeral=True,
        )
        return

    permissions = channel.permissions_for(bot_member)
    if not permissions.send_messages or not permissions.attach_files:
        await interaction.response.send_message(
            "J'ai besoin des permissions « Envoyer des messages » et "
            "« Joindre des fichiers » dans ce salon.",
            ephemeral=True,
        )
        return
    if isinstance(channel, discord.ForumChannel) and (
        not permissions.create_public_threads
        or not permissions.send_messages_in_threads
        or not permissions.manage_threads
    ):
        await interaction.response.send_message(
            "J'ai besoin des permissions « Créer des fils publics » et "
            "« Envoyer des messages dans les fils » et « Gérer les fils » "
            "dans ce forum.",
            ephemeral=True,
        )
        return

    with database_connection() as connection:
        publication_channel = connection.execute(
            "SELECT channel_id FROM fiche_channels WHERE guild_id = ?",
            (interaction.guild_id,),
        ).fetchone()
    if publication_channel is not None and publication_channel["channel_id"] == channel.id:
        await interaction.response.send_message(
            "Le salon de réception doit être différent du salon final des fiches.",
            ephemeral=True,
        )
        return

    with database_connection() as connection:
        connection.execute(
            """
            INSERT INTO fiche_review_channels (guild_id, channel_id)
            VALUES (?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET channel_id = excluded.channel_id
            """,
            (interaction.guild_id, channel.id),
        )

    await interaction.response.send_message(
        f"Les nouvelles fiches en attente seront envoyées au staff dans "
        f"{channel.mention}.",
        ephemeral=True,
    )


@bot.tree.command(
    name="retirer_reception_fiches",
    description="Désactiver la réception automatique des fiches en attente",
)
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
@app_commands.checks.has_permissions(manage_guild=True)
async def remove_fiche_review_channel(interaction: discord.Interaction) -> None:
    if interaction.guild_id is None:
        await interaction.response.send_message(
            "Cette commande doit être utilisée dans un serveur.",
            ephemeral=True,
        )
        return

    with database_connection() as connection:
        result = connection.execute(
            "DELETE FROM fiche_review_channels WHERE guild_id = ?",
            (interaction.guild_id,),
        )

    if result.rowcount == 0:
        await interaction.response.send_message(
            "Aucun salon de réception des fiches n'était configuré.",
            ephemeral=True,
        )
        return

    await interaction.response.send_message(
        "La réception automatique des fiches en attente est désactivée.",
        ephemeral=True,
    )


@bot.tree.command(
    name="configurer_salon_annonces",
    description="Choisir le salon pour annoncer les personnages validés",
)
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
@app_commands.checks.has_permissions(manage_guild=True)
@app_commands.describe(channel="Salon texte pour les annonces de personnages")
async def configure_character_announcement_channel(
    interaction: discord.Interaction,
    channel: discord.TextChannel,
) -> None:
    if interaction.guild is None or interaction.guild_id is None:
        await interaction.response.send_message(
            "Cette commande doit être utilisée dans un serveur.",
            ephemeral=True,
        )
        return

    bot_member = interaction.guild.me
    if bot_member is None:
        await interaction.response.send_message(
            "Je ne peux pas vérifier mes permissions dans ce serveur.",
            ephemeral=True,
        )
        return

    if not channel.permissions_for(bot_member).send_messages:
        await interaction.response.send_message(
            "J'ai besoin de la permission « Envoyer des messages » dans ce salon.",
            ephemeral=True,
        )
        return

    with database_connection() as connection:
        connection.execute(
            """
            INSERT INTO character_announcement_channels (guild_id, channel_id)
            VALUES (?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET channel_id = excluded.channel_id
            """,
            (interaction.guild_id, channel.id),
        )

    await interaction.response.send_message(
        f"Les nouveaux personnages validés seront annoncés dans {channel.mention}, "
        "avec une mention de leur joueur.",
        ephemeral=True,
    )


@bot.tree.command(
    name="retirer_salon_annonces",
    description="Désactiver les annonces de nouveaux personnages",
)
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
@app_commands.checks.has_permissions(manage_guild=True)
async def remove_character_announcement_channel(
    interaction: discord.Interaction,
) -> None:
    if interaction.guild_id is None:
        await interaction.response.send_message(
            "Cette commande doit être utilisée dans un serveur.",
            ephemeral=True,
        )
        return

    with database_connection() as connection:
        result = connection.execute(
            "DELETE FROM character_announcement_channels WHERE guild_id = ?",
            (interaction.guild_id,),
        )

    if result.rowcount == 0:
        await interaction.response.send_message(
            "Aucun salon d'annonce de personnages n'était configuré.",
            ephemeral=True,
        )
        return

    await interaction.response.send_message(
        "Les annonces de nouveaux personnages sont désactivées.",
        ephemeral=True,
    )


@bot.tree.command(
    name="configurer_salon_suppressions",
    description="Choisir le salon pour notifier les fiches archivées",
)
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
@app_commands.checks.has_permissions(manage_guild=True)
@app_commands.describe(channel="Salon texte pour les notifications d'archivage")
async def configure_character_deletion_channel(
    interaction: discord.Interaction,
    channel: discord.TextChannel,
) -> None:
    if interaction.guild is None or interaction.guild_id is None:
        await interaction.response.send_message(
            "Cette commande doit être utilisée dans un serveur.",
            ephemeral=True,
        )
        return

    bot_member = interaction.guild.me
    if bot_member is None:
        await interaction.response.send_message(
            "Je ne peux pas vérifier mes permissions dans ce serveur.",
            ephemeral=True,
        )
        return
    if not channel.permissions_for(bot_member).send_messages:
        await interaction.response.send_message(
            "J'ai besoin de la permission « Envoyer des messages » dans ce salon.",
            ephemeral=True,
        )
        return

    with database_connection() as connection:
        connection.execute(
            """
            INSERT INTO character_deletion_channels (guild_id, channel_id)
            VALUES (?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET channel_id = excluded.channel_id
            """,
            (interaction.guild_id, channel.id),
        )
    await interaction.response.send_message(
        f"Les suppressions de fiches seront annoncées dans {channel.mention}, "
        "avec le membre et la raison.",
        ephemeral=True,
    )


@bot.tree.command(
    name="retirer_salon_suppressions",
    description="Désactiver les notifications de fiches archivées",
)
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
@app_commands.checks.has_permissions(manage_guild=True)
async def remove_character_deletion_channel(
    interaction: discord.Interaction,
) -> None:
    if interaction.guild_id is None:
        await interaction.response.send_message(
            "Cette commande doit être utilisée dans un serveur.",
            ephemeral=True,
        )
        return

    with database_connection() as connection:
        result = connection.execute(
            "DELETE FROM character_deletion_channels WHERE guild_id = ?",
            (interaction.guild_id,),
        )
    if result.rowcount == 0:
        await interaction.response.send_message(
            "Aucun salon de notifications de suppression n'était configuré.",
            ephemeral=True,
        )
        return
    await interaction.response.send_message(
        "Les notifications de suppression de fiches sont désactivées.",
        ephemeral=True,
    )


@bot.event
async def on_message(message: discord.Message) -> None:
    if (
        message.guild is None
        or message.guild.id != AUTHORIZED_GUILD_ID
        or message.author.bot
    ):
        return

    await moderate(database_connection,message)


def help_section(cmd):
    if cmd.root_parent is test_group:
        return "dev"
    if cmd.default_permissions or cmd.qualified_name in {
        "kuronet profils", "kuronet tendances", "kuronet moderation", "kuronet rapprocher"
    }:
        return "admin"
    return "public"


@bot.tree.command(name="help", description="Consulter le guide des commandes de Rolevia en privé")
@app_commands.describe(rubrique="Public pour les joueurs, admin pour la gestion, dev pour les simulations")
async def role_help(interaction: discord.Interaction, rubrique: Literal["public","admin","dev"]="public"):
    i = interaction
    if i.guild_id != AUTHORIZED_GUILD_ID or not i.guild:
        return await reply(i,"Aide réservée au serveur RP.")
    send = test_reply if current_lab((i.guild_id,i.user.id)) else reply
    owner = i.user.id == i.guild.owner_id
    if rubrique == "admin" and not (owner or staff(i)):
        return await send(i,"La rubrique admin requiert la permission Gérer le serveur.")
    if rubrique == "dev" and not (owner or i.user.id == DEVELOPER_USER_ID):
        return await send(i,"La rubrique dev est réservée au propriétaire et au développeur de Rolevia.")
    title, intro, color = {
        "public": ("Joueurs","Commence par ta fiche RP. Certaines commandes demandent une fiche validée ou un module actif.",0x279B87),
        "admin": ("Administration","Les réglages concernent le serveur réel. Conserve les huit lieux RP et exclus les forums communautaires et l’hôpital.",0xCF8821),
        "dev": ("Développement","Seul le propriétaire peut exécuter /test. Commence par /test activer et termine par /test desactiver.",0x8263D5),
    }[rubrique]
    embed = discord.Embed(title=f"Rolevia · {title}", description=intro, color=color)
    groups = {}
    # Après synchronisation les commandes sont enregistrées sur le serveur uniquement.
    server = discord.Object(id=i.guild_id)
    guild = server if bot.tree.get_command("help",guild=server) else None
    for cmd in bot.tree.walk_commands(guild=guild):
        if isinstance(cmd,app_commands.Group) or help_section(cmd) != rubrique:
            continue
        if cmd.root_parent is kuronet:
            category = "KuroNet"
        elif rubrique == "dev":
            category = "Simulations"
        elif rubrique == "admin":
            category = "Configuration"
        elif cmd.name in ("ville","civique","mysteres","destins","intime","vivante","hrp"):
            category = "Vie de la cité"
        else:
            category = "Jeu de rôle"
        description = cmd.description if cmd.description != "…" else "Afficher les options dans Discord"
        groups.setdefault(category,[]).append(f"`/{cmd.qualified_name}` · {description}")
    for category, lines in groups.items():
        value = ""
        for line in sorted(lines):
            if len(value)+len(line)+1 > 1024:
                embed.add_field(name=category,value=value,inline=False)
                category = "Suite"
                value = ""
            value += line+"\n"
        embed.add_field(name=category,value=value,inline=False)
    if rubrique == "dev":
        embed.add_field(name="Suivi de la simulation", value=(
            "`/test module module:systeme action:diagnostic`\n"
            "`/test module module:systeme action:rapport page:1`"),inline=False)
    embed.set_footer(text="Saisis une commande dans Discord pour voir ses paramètres.")
    await send(i,"**Guide des commandes**",embed=embed)


def run_tests():
    """Exécuter avec python -B bot.py --tests, sans réseau ni fichier SQLite."""
    import tempfile
    import unittest
    from unittest.mock import patch

    # Les tests historiques importent les anciens modules et rouvrent
    # plusieurs connexions au même chemin, parfois dans deux threads.
    connect = sqlite3.connect

    class MemoryFolder:
        name = "."

        def __init__(self):
            self.bases = {}
            self.redirect = patch.object(sqlite3, "connect", self.open)
            self.redirect.start()

        def open(self, path, *args, **kwargs):
            if str(path) == ":memory:":
                return connect(":memory:")
            if re.fullmatch(r"file:/roletest-[a-f0-9]{32}\?vfs=memdb",str(path)):
                return connect(path,*args,**kwargs)
            uri = f"file:/test-{Path(path).name}?vfs=memdb"
            if uri not in self.bases:
                self.bases[uri] = connect(uri, uri=True, check_same_thread=False)
            return connect(uri, uri=True)

        def __enter__(self):
            return self.name

        def __exit__(self, *exc):
            self.cleanup()

        def cleanup(self):
            self.redirect.stop()
            for db in self.bases.values():
                db.close()

    class SandboxTests(unittest.IsolatedAsyncioTestCase):
        async def asyncSetUp(self):
            from unittest.mock import AsyncMock
            self.key = AUTHORIZED_GUILD_ID, 111
            self.i = SimpleNamespace(guild_id=self.key[0], guild=SimpleNamespace(owner_id=111),
                user=SimpleNamespace(id=111), id=0, data={"name":"test"},
                response=SimpleNamespace(is_done=lambda:False, send_message=AsyncMock()))
            self.enterContext(patch.object(sys.modules[__name__], "database_connection",
                                           side_effect=AssertionError("Accès à la base réelle")))
            await self.call("activer")

        async def asyncTearDown(self):
            if self.key in labs:
                stop_lab(self.key, labs[self.key])

        async def call(self, cmd, **kwargs):
            self.i.id += 1
            await test_group.get_command(cmd).callback(self.i, **kwargs)
            call = self.i.response.send_message.await_args
            self.assertTrue(call.kwargs["ephemeral"])
            self.assertTrue(call.args[0].startswith(TEST_LABEL))
            return call.args[0]

        async def create(self, name):
            await self.call("creer", nom=name, age=25, race="Mage", metier="Garde")

        def button(self):
            return self.i.response.send_message.await_args.kwargs["view"].children[0]

        async def test_help_sections(self):
            self.i.data={"name":"help"}
            self.assertTrue(await bot.tree.interaction_check(self.i))
            for section, expected, excluded in (
                ("public","/argent","/reglage"),("admin","/reglage","/test activer"),
                ("dev","/test activer","/reglage")):
                await role_help.callback(self.i,section)
                response=self.i.response.send_message.await_args
                self.assertIn(TEST_LABEL,response.args[0])
                self.assertTrue(response.kwargs["ephemeral"])
                embed=response.kwargs["embed"]
                self.assertLessEqual(len(embed),6000)
                self.assertTrue(all(len(f.value)<=1024 for f in embed.fields))
                content=" ".join(f.value for f in embed.fields)
                self.assertIn(expected,content)
                self.assertNotIn(excluded,content)
                if section=="public":
                    self.assertNotIn("/kuronet moderation",content)
                    self.assertNotIn("/test ",content)

        async def test_help_permissions(self):
            for uid,admin,section,allowed in (
                (112,False,"public",True),(112,False,"admin",False),(112,True,"admin",True),
                (112,True,"dev",False),(DEVELOPER_USER_ID,False,"dev",True),
                (DEVELOPER_USER_ID,False,"admin",False)):
                self.i.user.id=uid
                self.i.permissions=SimpleNamespace(manage_guild=admin)
                await role_help.callback(self.i,section)
                kwargs=self.i.response.send_message.await_args.kwargs
                self.assertTrue(kwargs["ephemeral"])
                self.assertEqual("embed" in kwargs,allowed)

        async def test_owner_and_expiry(self):
            self.i.user.id = 112
            self.assertFalse(await bot.tree.interaction_check(self.i))
            with self.assertRaises(Refus):
                await self.call("liste")
            self.i.data["name"] = "payer"
            self.assertTrue(await bot.tree.interaction_check(self.i))
            self.i.user.id = 111
            self.assertFalse(await bot.tree.interaction_check(self.i))
            self.assertFalse(await RealControls().interaction_check(self.i))
            lab = labs[self.key]
            lab.until = 0
            self.assertTrue(await bot.tree.interaction_check(self.i))
            self.assertNotIn(self.key, labs)
            with self.assertRaises(sqlite3.ProgrammingError):
                lab.db.execute("SELECT 1")

        async def test_pay_sms_reset(self):
            await self.create("Alice")
            await self.call("telephone", action="activer")
            await self.create("Bob")
            await self.call("telephone", action="activer")
            await self.call("argent", personnage="Bob", montant=100)
            await self.call("payer", personnage="Alice", montant=40)
            button = self.button()
            await button.callback(self.i)
            await button.callback(self.i)
            lab = labs[self.key]
            self.assertEqual(lab.actor("Alice")["money"], 40)
            self.assertEqual(lab.actor()["money"], 60)
            with self.assertRaises(Refus):
                await self.call("sms", personnage="99999", texte="inconnu")
            await self.call("sms", personnage="Alice", texte="bonjour")
            await self.call("selectionner", personnage="Alice")
            self.assertIn("bonjour", await self.call("telephone", action="lire"))
            await self.call("telephone", action="bloquer", personnage="Bob")
            with self.assertRaises(Refus):
                await self.call("sms", personnage="Bob", texte="bloqué")
            await self.call("payer", personnage="Bob", montant=10)
            stale = self.button()
            await self.call("reinitialiser")
            self.assertIs(labs[self.key], lab)
            await self.button().callback(self.i)
            await stale.callback(self.i)
            self.assertIn("Page vide", await self.call("liste"))
            await self.call("desactiver")
            self.assertFalse(labs)

        async def test_kuronet(self):
            await self.create("Alice")
            await self.call("kuronet",action="profil")
            for text in ("@everyone","06 11 22 33 44","https://exemple.fr","HRP"):
                with self.assertRaises(Refus):
                    await self.call("kuronet",action="publier",texte=text)
            await self.call("kuronet",action="publier",texte="Lune",mots="nuit, ciel")
            await self.call("kuronet",action="confirmer",numero=1)
            with self.assertRaises(Refus):
                await self.call("kuronet",action="valider",numero=1)
            await self.create("Bob")
            await self.call("kuronet",action="profil")
            await self.call("kuronet",action="valider",numero=1)
            with self.assertRaises(Refus):
                await self.call("kuronet",action="valider",numero=1)
            self.assertIn("Lune",await self.call("kuronet",action="fil"))
            for _ in range(2):
                await self.call("kuronet",action="reagir",numero=1)
            lab = labs[self.key]
            self.assertEqual(trends(lab)[0]["score"],1)
            await self.call("avancer",heures=169)
            self.assertFalse(trends(lab))
            await self.call("kuronet",action="bloquer",pseudo="Alice")
            self.assertNotIn("Lune",await self.call("kuronet",action="fil"))
            with self.assertRaises(Refus):
                await self.call("kuronet",action="commenter",texte="test",numero=1)
            await self.call("fiche",personnage="Alice",action="archiver")
            self.assertEqual(post(lab,1)["body"],"Lune")
            self.assertIsNone(lab.actor()["place"])
            for cid in FORUMS.values():
                self.assertTrue(excluded(lab,cid))
                self.assertFalse(tracks_position(lab.g,SimpleNamespace(id=int(cid))))
            self.assertEqual(len(PREVIEW["lieux"]),8)

        async def test_cancel_payment(self):
            await self.create("Alice")
            await self.create("Bob")
            await self.call("argent",personnage="Bob",montant=50)
            await self.call("payer",personnage="Alice",montant=20)
            view = self.i.response.send_message.await_args.kwargs["view"]
            await view.children[1].callback(self.i)
            await view.children[0].callback(self.i)
            self.assertEqual(labs[self.key].actor()["money"],50)

        async def test_ville(self):
            await self.create("Alice")
            lab=labs[self.key]
            sale=lab.actor()
            n=city_offer(lab,sale,"location","Chambre",20,4,"room")
            with self.assertRaises(Refus):
                city_offer(lab,sale,"location","Chambre",20,5,"bad")
            await self.create("Bob")
            await self.call("argent",personnage="Bob",montant=50)
            await self.call("module",module="ville",action="devis",numero=n)
            button=self.button()
            await button.callback(self.i)
            await button.callback(self.i)
            self.assertEqual(lab.actor()["money"],30)
            self.assertEqual(item(lab,"ville",n)["data"]["stock"],3)
            with self.assertRaises(Refus):
                quote(lab,lab.actor(),n,1)
            ref=lab.db.execute("SELECT token FROM ext_orders").fetchone()[0]
            order_action(lab,sale,ref,"rembourser",True)
            with self.assertRaises(Refus):
                order_action(lab,sale,ref,"rembourser",True)
            self.assertEqual(lab.actor()["money"],50)
            job=city_offer(lab,sale,"embauche","Service",10,1,"job")
            lab.credit(sale["p"],20)
            purchase(lab,lab.actor(),job,1,10,"hire")
            order_action(lab,sale,"hire","remunerer",True)
            with self.assertRaises(Refus):
                work_result(lab,lab.actor(),"")
            self.assertIsNone(lab.actor()["place"])

        async def test_civique(self):
            await self.create("Alice")
            await self.create("Bob")
            async def act(action,**kw):
                return await self.call("module",module="civique",action=action,**kw)
            await act("creer",genre="proposition",titre="Parc",heures=1)
            await act("voter",numero=1,texte="oui")
            with self.assertRaises(Refus):
                await act("voter",numero=1,texte="non")
            await act("creer",genre="casier",titre="Fictif",texte="privé",personnage="Alice",responsable=True)
            with self.assertRaises(Refus):
                await act("voir",numero=2)
            await act("creer",genre="budget",titre="Travaux",montant=100,responsable=True)
            await act("creer",genre="depense",titre="Parc",montant=35,responsable=True)
            await self.call("selectionner",personnage="Alice")
            self.assertIn("privé",await act("voir",numero=2))
            await act("valider",numero=3,responsable=True)
            await act("valider",numero=4,responsable=True)
            self.assertEqual(treasury(labs[self.key]),65)
            await self.call("avancer")
            with self.assertRaises(Refus):
                await act("voter",numero=1,texte="oui")

        async def test_destins(self):
            await self.create("Alice")
            await self.create("Bob")
            async def act(action,**kw):
                return await self.call("module",module="destins",action=action,**kw)
            await act("ecrire",texte="Mon secret")
            await act("creer",genre="colis",titre="Boîte",texte="objet caché",personnage="Alice")
            await self.call("selectionner",personnage="Alice")
            self.assertNotIn("Mon secret",await act("exporter"))
            self.assertNotIn("Mon secret",await self.call("journal"))
            with self.assertRaises(Refus):
                await act("supprimer",numero=1)
            self.assertNotIn("objet caché",await act("voir",numero=1))
            await act("accepter",numero=1)
            self.assertIn("objet caché",await act("voir",numero=1))
            await self.call("selectionner",personnage="Bob")
            self.assertIn("Mon secret",await act("exporter"))
            await act("supprimer",numero=1)
            self.assertNotIn("Mon secret",await act("exporter"))

        async def test_mysteres(self):
            await self.create("Alice")
            await self.create("Bob")
            async def act(action,**kw):
                return await self.call("module",module="mysteres",action=action,**kw)
            await act("creer",genre="secret",titre="Jardin",texte="solution")
            await act("creer",genre="relique",titre="Épée")
            await act("creer",genre="relique",titre="Épée")
            await self.call("selectionner",personnage="Alice")
            with self.assertRaises(Refus):
                await act("voir",numero=1)
            await act("valider",numero=1,responsable=True)
            with self.assertRaises(Refus):
                await act("voir",numero=1)
            await act("valider",numero=2,responsable=True)
            with self.assertRaises(Refus):
                await act("valider",numero=3,responsable=True)
            await self.call("selectionner",personnage="Bob")
            await act("debloquer",numero=1,personnage="Alice",responsable=True)
            await act("transmettre",numero=2,personnage="Alice")
            await self.call("selectionner",personnage="Alice")
            self.assertIn("solution",await act("voir",numero=1))
            self.assertEqual(len(QUESTS),3)

        async def test_vivante_hrp(self):
            await self.create("Alice")
            await self.create("Bob")
            g=labs[self.key]
            n=weekly(g)
            self.assertEqual(n,weekly(g))
            await self.call("avancer",heures=168)
            self.assertNotEqual(item(g,"vivante",n)["title"],item(g,"vivante",weekly(g))["title"])
            async def act(action,**kw):
                return await self.call("module",module="vivante",action=action,numero=n,responsable=True,**kw)
            await act("valider")
            await act("jouer",heures=1)
            await act("participer",texte="Aider")
            await self.call("avancer")
            await act("resoudre",texte="Réparer")
            self.assertEqual(item(g,"vivante",n)["state"],"résolu")
            await self.call("module",module="hrp",action="creer",genre="award",titre="Entraide",personnage="Alice")
            with self.assertRaises(Refus):
                await self.call("module",module="hrp",action="voter",numero=3,texte="oui")
            await self.call("selectionner",personnage="Alice")
            await self.call("module",module="hrp",action="accepter",numero=3)
            await self.call("module",module="hrp",action="voter",numero=3,texte="oui")
            with self.assertRaises(Refus):
                await self.call("module",module="hrp",action="voter",numero=3,texte="oui")

        async def test_restart_concurrency(self):
            from concurrent.futures import ThreadPoolExecutor
            from threading import Barrier
            import tempfile
            await self.create("Alice")
            await self.create("Bob")
            await self.create("Camille")
            lab=labs[self.key]
            lab.credit(lab.actor("bob")["p"],50)
            lab.credit(lab.actor()["p"],50)
            n=city_offer(lab,lab.actor("alice"),"bus","Dernier siège",25,1,"ticket")
            kn_profile(lab,lab.actor(),"camille")
            draft=kn_draft(lab,lab.actor(),"token","Texte")
            lab.run("UPDATE kn_posts SET state='attente' WHERE g=?",)
            claim_post(lab,draft["id"],111)
            lab.db.commit()
            barrier=Barrier(2)
            with tempfile.TemporaryDirectory():
                with sqlite3.connect("race") as db:
                    lab.db.backup(db)
                db.close()
                def buy(uid):
                    conn=sqlite3.connect("race")
                    conn.row_factory=sqlite3.Row
                    try:
                        barrier.wait(timeout=3)
                        with conn:
                            game=Game(conn,lab.g)
                            purchase(game,game.player(uid),n,1,25,str(uid))
                        return 1
                    except Refus:
                        return 0
                    finally:
                        conn.close()
                with ThreadPoolExecutor(2) as pool:
                    self.assertEqual(sum(pool.map(buy,[2,3])),1)
                with sqlite3.connect("race") as db:
                    db.row_factory=sqlite3.Row
                    migrate(db)
                    game=Game(db,lab.g)
                    self.assertFalse(any(enabled(game,m) for m in FORUMS))
                    self.assertEqual(game.player(1)["money"],25)
                    self.assertEqual(item(game,"ville",n)["data"]["stock"],0)
                    with self.assertRaises(Refus):
                        claim_post(game,draft["id"],111)
                db.close()

        async def test_forum_delivery(self):
            from unittest.mock import AsyncMock,Mock
            await self.create("Alice")
            await self.create("Bob")
            lab=labs[self.key]
            module=sys.modules[__name__]
            @contextmanager
            def isolated():
                with lab.db:
                    yield lab.db
            self.enterContext(patch.object(module,"database_connection",isolated))
            stop_lab_key=labs.pop(self.key)
            self.addCleanup(stop_lab_key.db.close)
            self.addCleanup(stop_lab_key.timer.cancel)
            forum=Mock(spec=discord.ForumChannel)
            forum.id=int(FORUMS["kuronet"])
            forum.flags=SimpleNamespace(require_tag=False)
            forum.available_tags=[]
            forum.permissions_for.return_value=SimpleNamespace(view_channel=True,send_messages=True,
                send_messages_in_threads=True,read_message_history=True)
            thread=Mock(spec=discord.Thread)
            thread.id=1234
            thread.parent_id=forum.id
            thread.archived=False
            thread.locked=False
            thread.send=AsyncMock(return_value=SimpleNamespace(id=1235))
            forum.create_thread=AsyncMock(return_value=(thread,SimpleNamespace(id=1234)))
            guild=SimpleNamespace(id=self.key[0],get_channel=lambda _:forum,me=SimpleNamespace(id=999),
                get_thread=lambda _:thread,fetch_member=AsyncMock(return_value=SimpleNamespace(id=1)))
            def interaction(uid):
                return SimpleNamespace(guild=guild,guild_id=self.key[0],user=SimpleNamespace(id=uid),
                    permissions=SimpleNamespace(manage_guild=uid==2),id=100+uid,
                    response=SimpleNamespace(is_done=lambda:False,send_message=AsyncMock(),defer=AsyncMock()))
            author,reviewer=interaction(1),interaction(2)
            with self.assertRaisesRegex(Refus,"désactivé"):
                await profile_net.callback(author,"alice")
            lab.run("INSERT INTO ext_flags VALUES(?,?,1,NULL)","kuronet")
            await profile_net.callback(author,"alice")
            await review_profile.callback(reviewer,"alice")
            await reviewer.response.send_message.await_args.kwargs["view"].children[0].callback(reviewer)
            await preview_net(author,"Bonjour")
            confirm=author.response.send_message.await_args.kwargs["view"].children[0]
            await confirm.callback(author)
            await confirm.callback(author)
            forum.create_thread.assert_not_awaited()
            with self.assertRaises(Refus):
                await deliver_net(author,1)
            forum.permissions_for.return_value.send_messages=False
            with self.assertRaisesRegex(Refus,"send_messages"):
                await deliver_net(reviewer,1)
            forum.permissions_for.return_value.send_messages=True
            await deliver_net(reviewer,1)
            with self.assertRaises(Refus):
                await deliver_net(reviewer,1)
            forum.create_thread.assert_awaited_once()
            self.assertEqual(post(lab,1)["thread"],"1234")
            self.assertFalse(forum.create_thread.await_args.kwargs["allowed_mentions"].everyone)
            author.id+=10
            await preview_net(author,"Réponse",parent=1)
            await author.response.send_message.await_args.kwargs["view"].children[0].callback(author)
            await deliver_net(reviewer,2)
            thread.send.assert_awaited_once()
            self.assertEqual(post(lab,2)["message"],"1235")
            self.assertIsNone(lab.actor()["place"])
            payload=SimpleNamespace(guild_id=self.key[0],member=SimpleNamespace(bot=True),
                                    user_id=2,channel_id=thread.id,message_id=1234,emoji="a")
            with patch.object(bot,"get_channel",return_value=thread):
                record_reaction(payload,True)
                self.assertFalse(trends(lab))
                payload.member.bot=False
                record_reaction(payload,True)
                payload.emoji="b"
                record_reaction(payload,True)
                self.assertEqual(trends(lab)[0]["score"],1)
                fake=SimpleNamespace(author=guild.me,id=1235,edit=AsyncMock())
                thread.fetch_message=AsyncMock(return_value=fake)
                await deliver_net(author,2,remove=True)
                fake.edit.assert_awaited_once()
                with self.assertRaisesRegex(Refus,"déjà été retiré"):
                    await deliver_net(reviewer,2,remove=True)
                fake.id=1234
                await deliver_net(reviewer,1,remove=True)
                self.assertEqual(fake.edit.await_count,2)
                native_update(payload,[1234],True)
                self.assertFalse(trends(lab))
                with self.assertRaises(Refus):
                    post(lab,2)

            author.id+=10
            await preview_net(author,"Autre sujet")
            await author.response.send_message.await_args.kwargs["view"].children[0].callback(author)
            thread.id=2234
            forum.create_thread.return_value=(thread,SimpleNamespace(id=2234))
            await deliver_net(reviewer,3)
            author.id+=10
            await preview_net(author,"Réponse tardive",parent=3)
            await author.response.send_message.await_args.kwargs["view"].children[0].callback(author)
            async def concurrent_delete(**kwargs):
                with lab.db:
                    retire_content(lab,3)
                return SimpleNamespace(id=2235)
            thread.send.side_effect=concurrent_delete
            with self.assertRaisesRegex(Refus,"État modifié"):
                await deliver_net(reviewer,4)
            self.assertEqual(tuple(lab.run("SELECT state,body FROM kn_posts WHERE g=? AND id=4").fetchone()),
                             ("retiré",""))

        async def test_forum_boundaries(self):
            from unittest.mock import Mock,AsyncMock
            for cid in FORUMS.values():
                channel=SimpleNamespace(name="forum",id=int(cid))
                thread=Mock(spec=discord.Thread)
                thread.parent=channel
                thread.name="fil"
                thread.id=999
                for target in (channel,thread):
                    factory=Mock()
                    await moderate(factory,SimpleNamespace(channel=target,guild=SimpleNamespace(id=self.key[0])))
                    factory.assert_not_called()
                    self.assertFalse(tracks_position(self.key[0],target))
                    self.assertIsNone(location(labs[self.key],target))
                with patch.object(sys.modules[__name__],"database_connection",return_value=labs[self.key].db):
                    with self.assertRaises(Refus):
                        await configure_rp_channel.callback(self.i,channel)
            self.assertEqual(labs[self.key].db.execute("SELECT COUNT(*) FROM rp_channels").fetchone()[0],8)

        async def test_no_inherited_rights(self):
            await self.create("Alice")
            lab=labs[self.key]
            old=lab.actor()
            kn_profile(lab,old,"alice")
            r=kn_draft(lab,old,"first","Souvenir")
            lab.run("UPDATE kn_posts SET state='visible' WHERE g=?")
            lab.db.execute("UPDATE characters SET status='archived'")
            self.assertTrue(reserve(lab.db,lab.g,old["user_id"]))
            lab.run("""INSERT INTO characters(guild_id,user_id,name,age,race,job,profile_data)
                       VALUES(?,?,'second',30,'mage','garde','{}')""",old["user_id"])
            self.assertNotEqual(lab.actor()["p"],old["p"])
            self.assertEqual(post(lab,r["id"])["p"],old["p"])
            lab.db.commit()
            with self.assertRaises(Refus):
                await self.call("kuronet",action="retirer",numero=r["id"])
            with self.assertRaises(Refus):
                kn_profile(lab,lab.actor(),"alice")

        async def test_paris_and_independent_flags(self):
            lab=labs[self.key]
            game=Game(lab.db,lab.g)
            for module in FORUMS:
                self.assertFalse(enabled(game,module))
            game.run("INSERT INTO ext_flags VALUES(?,?,1,NULL)","ville")
            self.assertEqual([m for m in FORUMS if enabled(game,m)],["ville"])
            for month,offset in ((1,3600),(7,7200)):
                ts=datetime(2026,month,1,tzinfo=timezone.utc).timestamp()
                self.assertEqual(paris_date(ts).utcoffset().total_seconds(),offset)

        async def net(self, action, **kwargs):
            return await self.call("kuronet",action=action,**kwargs)

        async def system(self, action, **kwargs):
            return await self.call("module",module="systeme",action=action,**kwargs)

        async def test_lab_media_roles(self):
            await self.create("Alice")
            await self.net("controle")
            await self.net("profil",photo="jpeg",texte="Biographie")
            with self.assertRaises(Refus):
                await self.net("publier",texte="Essai")
            with self.assertRaises(Refus):
                await self.net("valider_profil",pseudo="alice",responsable=True)
            await self.create("Bob")
            await self.net("permissions",responsable=True)
            await self.net("valider_profil",pseudo="alice")
            await self.call("selectionner",personnage="Alice")
            for params in ({"photo":"png"},{"photo":"gif","description":"Lune"},
                           {"photo":"png","description":"Ciel","taille":5000001},
                           {"photo":"png","description":"Ciel","autorisee":False},
                           {"tag":"Palais officiel"},{"tag":"Tendances"},{"tag":"inconnu"}):
                with self.assertRaises(Refus):
                    await self.net("publier",texte="Annonce",**params)
            await self.net("permissions",palais=True)
            await self.net("publier",texte="Annonce",tag="Palais officiel",photo="png",description="Ciel")
            await self.button().callback(self.i)
            await self.net("permissions",palais=False)
            await self.call("selectionner",personnage="Bob")
            with self.assertRaises(Refus):
                await self.net("valider",numero=1)
            await self.call("selectionner",personnage="Alice")
            await self.net("permissions",palais=True)
            await self.call("selectionner",personnage="Bob")
            await self.system("permission",genre="kuronet",texte="embed_links",activer=False)
            with self.assertRaises(Refus):
                await self.net("valider",numero=1)
            await self.system("permission",genre="kuronet",texte="embed_links",activer=True)
            await self.net("valider",numero=1)
            self.assertIn("Ciel",await self.net("voir",numero=1))

        async def test_lab_feed(self):
            await self.create("Alice")
            await self.net("profil")
            await self.create("Bob")
            await self.net("profil")
            await self.net("suivre",pseudo="alice")
            await self.net("notifications")
            await self.call("selectionner",personnage="Alice")
            await self.net("publier",texte="Annonce")
            await self.net("confirmer",numero=1)
            await self.call("selectionner",personnage="Bob")
            await self.net("valider",numero=1)
            self.assertIn("nº 1",await self.net("boite"))
            self.assertIn("Annonce",await self.net("fil",abonnements=True))
            await self.net("masquer",pseudo="alice")
            self.assertNotIn("Annonce",await self.net("fil"))
            await self.net("afficher",pseudo="alice")
            await self.net("ne_plus_suivre",pseudo="alice")
            self.assertNotIn("Annonce",await self.net("fil",abonnements=True))
            await self.net("bloquer",pseudo="alice")
            await self.net("debloquer",pseudo="alice")
            await self.net("suivre",pseudo="alice")
            await self.net("notifications",activer=False)
            await self.net("signaler",numero=1,texte="motif privé")
            with self.assertRaises(Refus):
                await self.net("signalements")
            self.assertIn("motif privé",await self.net("signalements",responsable=True))
            self.assertNotIn("motif privé",await self.call("journal"))
            await self.call("selectionner",personnage="Alice")
            await self.net("modifier",numero=1,texte="Révision")
            await self.net("confirmer",numero=2)
            await self.net("publier",texte="Autre")
            await self.net("confirmer",numero=3)
            await self.call("selectionner",personnage="Bob")
            await self.net("valider",numero=2)
            await self.net("valider",numero=3)
            self.assertIn("Révision",await self.net("voir",numero=1))
            self.assertNotIn("nº 3",await self.net("boite"))
            await self.net("reagir",numero=1,robot=True)
            self.assertFalse(trends(labs[self.key]))
            await self.net("reagir",numero=1)
            await self.net("retirer_reaction",numero=1)
            self.assertFalse(trends(labs[self.key]))

        async def test_lab_recovery(self):
            await self.create("Alice")
            await self.net("profil")
            await self.net("publier",texte="Essai")
            await self.i.response.send_message.await_args.kwargs["view"].children[1].callback(self.i)
            with self.assertRaises(Refus):
                await self.net("confirmer",numero=1)
            for n in (2,3):
                await self.net("publier",texte="Message")
                await self.net("confirmer",numero=n)
            await self.net("publier",texte="Ancien bouton")
            button=self.button()
            await self.create("Bob")
            await self.net("valider",numero=2,panne="apres")
            await self.net("valider",numero=3,panne="avant")
            await self.system("redemarrer")
            await self.net("rapprocher",numero=2,responsable=True)
            with self.assertRaises(Refus):
                await self.net("rapprocher",numero=2,responsable=True)
            with self.assertRaises(Refus):
                await self.net("rapprocher",numero=3,responsable=True)
            self.assertEqual((await self.net("fil")).count("Message"),1)
            await self.call("selectionner",personnage="Alice")
            await button.callback(self.i)
            post(labs[self.key],4,"aperçu")
            await self.call("avancer")
            with self.assertRaises(Refus):
                await self.net("confirmer",numero=4)

        async def test_lab_controls(self):
            await self.create("Alice")
            await self.system("desactiver",genre="ville")
            with self.assertRaises(Refus):
                await self.call("module",module="ville",action="liste")
            await self.system("activer",genre="ville")
            await self.call("module",module="hrp",action="lier_hrp",genre="galerie",titre="Galerie",
                            reference="101",responsable=True)
            self.assertIn("101",await self.call("module",module="hrp",action="ressources"))
            await self.system("acces",titre="Banque",texte="garde")
            with self.assertRaises(Refus):
                await self.call("deplacer",destination="Banque")
            await self.system("roles",texte="garde")
            await self.call("deplacer",destination="Banque")
            await self.system("salon_supprime",titre="Banque")
            with self.assertRaises(Refus):
                await self.call("localisation")
            self.assertIn("refusée",await self.system("unicite",personnage="Alice"))
            await self.call("fiche",personnage="Alice",action="archiver")
            await self.system("nouvelle_fiche",personnage="Alice",titre="Eva")
            self.assertIn("alice",await self.system("archives",personnage="Eva"))
            self.assertIsNone(labs[self.key].actor()["place"])
            self.assertIn("Europe/Paris",await self.call("meteo",fuseau="Europe/Paris",rythme=0))
            before=clock(labs[self.key])
            await self.call("avancer")
            self.assertEqual(before,clock(labs[self.key]))

        async def test_lab_concurrency(self):
            for kind in ("creation","deplacement","paiement","double_clic","stock"):
                for attempt in range(3):
                    with self.subTest(kind=kind,attempt=attempt):
                        self.assertIn("une validation sur deux",await self.system("concurrence",genre=kind))

        async def test_lab_profile_and_phone(self):
            await self.create("Alice")
            await self.call("fiche",personnage="Alice",action="modifier",metier="Médecin",race="Félin",sexe="Femelle")
            self.assertIn("Médecin",await self.call("fiche",personnage="Alice",action="roles"))
            for action in ("a_modifier","refuser","valider"):
                with self.assertRaises(Refus):
                    await self.call("fiche",personnage="Alice",action=action,responsable=False)
                await self.call("fiche",personnage="Alice",action=action)
            await self.call("fiche",personnage="Alice",action="ajouter_image",image="webp")
            self.assertIn("Images simulées · 1",await self.call("fiche",personnage="Alice",action="publication"))
            await self.call("telephone",action="activer")
            number=labs[self.key].actor()["number"]
            await self.create("Bob")
            await self.call("telephone",action="activer")
            await self.call("sms",numero=number,texte="perdu",panne=True)
            await self.call("delai",personnage="Bob")
            await self.call("sms",numero=number,texte="reçu")
            await self.call("selectionner",personnage="Alice")
            self.assertIn("reçu",await self.call("telephone",action="lire"))
            self.assertNotIn("perdu",await self.call("telephone",action="lire",message=2))
            self.assertIn("encore active",await self.system("expiration",texte="1799"))
            self.assertIn("expirée",await self.system("expiration",texte="1800"))
            self.assertEqual(labs[self.key].actor()["name"],"alice")

        async def test_profile(self):
            await self.create("Alice")
            await self.call("fiche", personnage="Alice", action="attente")
            with self.assertRaises(Refus):
                await self.call("travail")
            await self.call("fiche", personnage="Alice", action="valider")
            await self.call("travail")
            await self.call("fiche", personnage="Alice", action="deces")
            with self.assertRaises(Refus):
                await self.call("fiche", personnage="Alice", action="valider")
            self.assertIn("décédée", await self.call("fiche", personnage="Alice"))

        async def test_world(self):
            await self.create("Alice")
            await self.call("deplacer", destination="Banque", fil="A")
            self.assertIn("Banque / A", await self.call("localisation"))
            self.assertIn("Avertissement", await self.call("rp", lieu="Banque", fil="B"))
            self.assertIn("accepté", await self.call("rp", lieu="Banque", fil="A"))
            self.assertIn("refusé", await self.call("rp", lieu="Banque", fil="A", autorise=False))
            await self.call("travail")
            with self.assertRaises(Refus):
                await self.call("travail")
            await self.call("avancer")
            await self.call("travail")
            for mission in ("cle","chemin"):
                for action in ("accepter","progresser","progresser","valider"):
                    await self.call("quete", action=action, mission=mission, equipe="Équipe")
                with self.assertRaises(Refus):
                    await self.call("quete", action="valider", mission=mission)
            self.assertEqual(labs[self.key].actor()["money"], 130)

    class LegacyDeath(unittest.TestCase):
        def test_kurobika_scope(self):
            import asyncio
            from types import SimpleNamespace
            from unittest.mock import Mock

            guild = SimpleNamespace(id=AUTHORIZED_GUILD_ID)
            member = SimpleNamespace(id=42, guild=guild, roles=[])
            channel = SimpleNamespace(id=123, guild=guild, name="hôpital",
                permissions_for=lambda _: SimpleNamespace(view_channel=True, send_messages=True))
            game = Mock(g=str(guild.id))
            game.run.side_effect = lambda sql, *_: Mock(fetchone=lambda: "FROM rp_channels" in sql)
            game.get.side_effect = lambda key, default=None: default
            game.player.return_value = {"place": "123"}
            self.assertFalse(tracks_position(guild.id, channel))
            guard(game, channel, member)
            game.player.return_value = {"place": None}
            guard(game, channel, member)
            factory = Mock()
            asyncio.run(moderate(factory, SimpleNamespace(guild=guild, channel=channel)))
            factory.assert_not_called()
            interaction = SimpleNamespace(guild_id=guild.id)
            with self.assertRaises(Refus):
                asyncio.run(deplacer.callback(interaction, channel))
            channel.name = "lieu"
            for cid in PREVIEW["lieux"].values():
                channel.id = int(cid)
                self.assertTrue(tracks_position(guild.id, channel))
                with self.assertRaisesRegex(Refus, "ailleurs"):
                    guard(game, channel, member)


        def test_read_only(self):
            db = connect(":memory:")
            self.addCleanup(db.close)
            db.row_factory = sqlite3.Row
            db.execute("CREATE TABLE characters(guild_id INTEGER,user_id INTEGER,status TEXT,name TEXT,profile_data TEXT)")
            db.execute("INSERT INTO characters VALUES(1,2,'deceased','Mira','{}')")
            migrate(db)
            self.assertRaises(Refus, Game(db, 1).player, 2)
            self.assertFalse(reserve(db, 1, 2))
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE characters SET status='active'")

    modules = dict.fromkeys(("bot", "rolevia", "migration"), sys.modules[__name__])
    def guarded_connect(path,*args,**kwargs):
        if str(path)==":memory:" or re.fullmatch(r"file:/roletest-[a-f0-9]{32}\?vfs=memdb",str(path)):
            return connect(path,*args,**kwargs)
        raise AssertionError("Accès fichier SQLite interdit en recette.")

    import socket
    local_connect=socket.socket.connect
    def guarded_socket(sock,address):
        # Sous Windows, asyncio crée une paire de sockets de réveil sur la boucle locale.
        if isinstance(address,tuple) and address[0] in ("127.0.0.1","::1"):
            return local_connect(sock,address)
        raise AssertionError("Réseau externe interdit en recette.")

    with (patch.dict(sys.modules, modules), patch.object(tempfile, "TemporaryDirectory", MemoryFolder),
          patch.object(sqlite3,"connect",guarded_connect),
          patch.object(socket.socket,"connect",guarded_socket),
          patch.object(discord.http.HTTPClient,"request",side_effect=AssertionError("API Discord interdite en recette.")),
          patch.object(bot,"run",side_effect=AssertionError("Démarrage interdit en recette."))):
        suite = unittest.defaultTestLoader.discover(str(Path(__file__).parent / "tests"))
        suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(LegacyDeath))
        suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(SandboxTests))
        start=time.perf_counter()
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        failed,errors,ignored=len(result.failures),len(result.errors),len(result.skipped)
        passed=result.testsRun-failed-errors-ignored-len(result.expectedFailures)-len(result.unexpectedSuccesses)
        print(f"Recette · {result.testsRun} tests · {passed} réussis · {failed} échecs · {errors} erreurs · {ignored} ignorés · {time.perf_counter()-start:.3f} s")
        raise SystemExit(0 if result.wasSuccessful() and result.testsRun else 1)


EXTENSION_GUIDE = """
ROLEVIA · KUROBIKA · Guide des extensions
=========================================
Lecture hors ligne : .venv\\Scripts\\python -B bot.py --guide
Tests sans Discord : .venv\\Scripts\\python -B bot.py --tests
Les exemples utilisent des numéros fictifs. Sélectionner les membres, les rôles,
les fichiers et les salons dans Discord. Les options sans crochets dans la
référence automatique sont obligatoires. Laisser vides les options inutiles.

Installation, accès, retour arrière
-------------------------------------
Le lancement normal initialise les tables et synchronise les commandes du seul
serveur KUROBIKA. Avant toute mise en service autorisée, arrêter le bot et garder
une sauvegarde cohérente de la base et de la version précédente de bot.py.
La migration additive crée ext_flags, kn_profiles, kn_edges, kn_posts, kn_flags,
kn_hits, ext_items, ext_actions, ext_diary, ext_orders, payment_requests et les index.
La table payment_requests conserve les références et décisions de paiement.
Les anciennes demandes sont invalidées au changement de processus. Les reçus
de simulation restent en mémoire. Pour revenir en arrière, arrêter le processus,
remettre le code précédent et laisser la table additive inutilisée. Ne restaurer
une sauvegarde que si les écritures postérieures ont été réconciliées.
Le retrait efface le contenu local concerné. Revenir au code précédent ne le
récupère pas. Les copies Discord nécessitent une vérification indépendante.

Recette privée du propriétaire sur une session fictive neuve
-----------------------------------------------------------
/test activer
/test creer nom:Alice age:25 race:Elfe metier:Garde
/test kuronet action:profil
/test kuronet action:publier texte:Bal du soir
/test kuronet action:confirmer numero:1
/test creer nom:Bob age:28 race:Elfe metier:Mage
/test kuronet action:profil
/test kuronet action:valider numero:1
/test kuronet action:fil
/test selectionner personnage:Alice
/test kuronet action:retirer numero:1
/test kuronet action:retirer numero:1
/test kuronet action:fil
Attendre un seul retrait, un refus explicite puis un fil sans ce texte.
Adapter les numéros aux réponses. Ne pas confirmer aussi par bouton.
/test module module:systeme action:expiration_paiement texte:60
/test argent personnage:Alice montant:300
/test payer personnage:Bob montant:200
/test avancer heures:169
Cliquer sur Confirmer sur la demande initiale avant 60 secondes réelles.
Attendre un refus et des soldes inchangés. Refaire une demande et l’annuler,
puis en confirmer une nouvelle immédiatement. Vérifier un seul débit.
/test liste
/test module module:systeme action:permission genre:kuronet texte:read_message_history activer:False
/test module module:systeme action:verifier_permission genre:forum
/test module module:systeme action:verifier_permission genre:retirer
/test module module:systeme action:permission genre:kuronet texte:read_message_history activer:True
/test module module:systeme action:concurrence genre:stock
/test module module:systeme action:diagnostic
/test module module:systeme action:rapport page:1
/test desactiver
Le rapport privé contient les métadonnées de simulation, 12 entrées par page.
Le consulter avant de quitter. Une vraie relance du bot détruit la simulation.
La validité des nouvelles demandes est de 60 secondes par défaut, de 1 à 900.
Hors recette, le réglage réel correspondant est expiration_paiement, entier JSON.
La première échéance atteinte entre temps réel et horloge du jeu fait foi.

Contrôles simulés de KuroNet en plus de view_channel
----------------------------------------------------
forum · send_messages
fil_public / fil_prive · send_messages et create_public_threads / create_private_threads
commentaire · send_messages_in_threads
image / piece_jointe · send_messages et embed_links / attach_files
historique, modifier, retirer, rapprocher · read_message_history
archiver_fil, supprimer_fil, tag_modere · manage_threads
supprimer_autrui · manage_messages
reaction_bot · read_message_history et add_reactions
Ces sondes ne demandent aucun droit. Le retrait normal édite le message du bot.
Le blocage filtre les interactions gérées par Rolevia. Il ne rend pas privé
un fil Discord public et ne peut pas empêcher un clic de réaction native.

Sans ligne active dans ext_flags, aucune fonction réelle des modules ne démarre.
Les simulations n’utilisent pas ces indicateurs.

La commande /extension requiert Gérer le serveur côté utilisateur. Les actions
RP et la modération KuroNet exigent aussi une fiche active. Le paramètre role
désigne un rôle déjà existant, jamais attribué par le bot. Répéter ce paramètre
à chaque activation pour conserver le mandat. Son omission efface le mandat.
Le rôle de kuronet représente le Palais. Celui de civique est habilité au Palais,
aux enquêtes, procès et casiers. Choisir un rôle restreint adapté à ces pouvoirs.
Sans ce rôle, les actions déléguées restent indisponibles.

/extension module:kuronet actif:True role:@Représentants
/extension module:ville actif:True
/extension module:civique actif:True role:@PersonnelHabilité
/extension module:mysteres actif:True
/extension module:destins actif:True
/extension module:vivante actif:True
/extension module:hrp actif:True

Pour retirer un module, utiliser par exemple /extension module:ville actif:False.
Pour retirer le lot, répéter pour les sept clés puis arrêter le bot et rétablir
le bot.py précédent. Garder la base courante pour préserver les paiements et
les autres opérations intervenus depuis. Les tables supplémentaires resteront
inertes. Pour retrouver exactement le schéma antérieur, restaurer uniquement
une sauvegarde cohérente et vérifiée, après rapprochement des écritures plus
récentes. Une restauration brute perdrait ces écritures. Aucun retour arrière
SQLite ne peut retirer un message Discord déjà envoyé. Avant tout retrait,
traiter les remboursements et rapprocher les envois suspendus.

Le bot et le joueur doivent voir le forum concerné. Dans le salon de commande,
le joueur doit pouvoir utiliser les commandes d’application. Pour KuroNet,
prévoir aussi Envoyer des messages (créer des publications de forum), Envoyer
dans les fils et Lire l’historique. Intégrer des liens pour les images.
Gérer les fils uniquement pour les tags modérés. Aucun droit administrateur.
Les sept forums et leurs fils sont exclus de /configurer_rp. Aucun de ces
modules ne modifie la position, les permissions, les anciens salons ou la Gazette.

1. KuroNet
----------
/kuronet profil pseudo:lune bio:Chroniques du marché
/kuronet profils
/kuronet profils pseudo:lune
Un autre responsable examine la bio et l’image éventuelle puis confirme.
Le pseudo est réservé à la fiche, même archivée. Une modification de bio exige
une nouvelle validation. Pour consulter, utiliser consulter:True.
/kuronet publier texte:Le marché rouvre demain mots:marché,fête
/kuronet commenter publication:12 texte:Je viendrai
/kuronet modifier publication:12 texte:Ouverture dimanche
/kuronet retirer publication:12
Photo facultative via photo avec description obligatoire, PNG, JPEG ou WebP
jusqu’à 5 Mo. Les liens signés Discord peuvent expirer. Un post avec photo doit
être retiré puis soumis à nouveau pour changer le texte. Les réactions sont natives.
Utiliser le nom exact d’un tag existant dans tag. Palais officiel requiert le
mandat et la validation indépendante. Tendances exige la modération.
Après l’aperçu privé, Confirmer dans les 120 secondes transmet au staff.
/kuronet moderation action:attente
/kuronet moderation action:voir numero:12
/kuronet moderation action:valider numero:12
/kuronet moderation action:refuser numero:12
Contrôler le texte, les mots-clés, les droits sur les images, les coordonnées,
l’identité secrète et les données HRP avant chaque validation. Les contrôles
automatiques sont partiels. Un autre responsable valide, jamais l’auteur.
/kuronet moderation action:suspendus
/kuronet rapprocher numero:12 fil:#publication message:123456789012345678
Après un incident, vérifier d’abord le message du bot. Le rapprochement ne le
renvoie pas. Si aucun message n’existe, laisser la demande suspendue jusqu’à
vérification manuelle et soumettre une nouvelle demande uniquement après contrôle.
/kuronet suivre pseudo:lune
/kuronet ne_plus_suivre pseudo:lune
/kuronet fil abonnements:True
/kuronet masquer pseudo:lune
/kuronet afficher pseudo:lune
/kuronet bloquer pseudo:lune
/kuronet debloquer pseudo:lune
/kuronet notifications activer:True
/kuronet signaler publication:12 motif:Contenu à examiner
/kuronet moderation action:signalements
/kuronet tendances
Les notifications sont facultatives, sans reprise publique, pour les membres
disponibles en cache et autorisés. Le blocage masque le profil et le fil du
bot, interdit les interactions gérées et les envois concernés. Il ne masque
pas un message public, ni les réponses et réactions directement sur Discord.
Les tendances agrègent sur sept jours les comptes uniques des commentaires
validés et réactions observées. Les actions natives manquées hors ligne ne sont
pas reconstituées. Aucun classement n’est publié automatiquement.

2. Vie en ville
---------------
/ville action:offrir genre:location titre:Chambre du port prix:25 stock:4
/ville action:offrir genre:menu titre:Restaurant du pont prix:8 stock:20
/ville action:offrir genre:embauche titre:Service du soir prix:50
/ville action:liste
/ville action:devis numero:1 quantite:1
/ville action:commandes
/ville action:remunerer reference:123456789012345678
/ville action:rembourser reference:123456789012345678
/ville action:quitter numero:1
/ville action:fermer numero:1
Une offre par chambre, produit, billet, stand ou prestation. Le prix est unitaire.
Chaque occupant confirme son bail individuellement, quatre maximum par offre.
Le bail est payé une fois, sans prélèvement. Quitter ne rembourse pas. Le vendeur
confirme le remboursement intégral. Pour un emploi, l’employé accepte puis
l’employeur confirme la rémunération, soumise au délai de /travail. Le jeu de
fête donne un jet sans gain en argent. Pas de trajet automatique.

3. Vie civique
---------------
/civique action:creer genre:proposition titre:Planter un jardin heures:48
/civique action:voter numero:2 texte:oui
/civique action:voir numero:2
/civique action:creer genre:decret titre:Ouverture du parc
/civique action:valider numero:3
/civique action:creer genre:enquete titre:Une plume sur le seuil
/civique action:piste numero:4 cible:@Membre texte:Examiner le pont
/civique action:creer genre:proces titre:Audience du pont cible:@Défense
/civique action:temoigner numero:5 texte:Je suis passé au matin
/civique action:defense numero:5 texte:Je présente ma version
/civique action:verdict numero:5 texte:Affaire close
/civique action:creer genre:casier cible:@Membre titre:Dossier RP texte:Note fictive
/civique action:creer genre:budget titre:Entretien montant:500
/civique action:creer genre:depense titre:Pont montant:30
/civique action:bilan
Le créateur habilité du procès est juge. Le titre d’enquête est l’indice commun.
Un autre habilité valide le décret. Un autre responsable valide chaque écriture
comptable. Trésorerie purement narrative, sans impôt ni mouvement de portefeuille.

4. Mystères
------------
/mysteres action:creer genre:secret titre:Jardin texte:Indice réservé quete:cle
/mysteres action:valider numero:6
/mysteres action:debloquer numero:6 cible:@Membre
/mysteres action:creer genre:portail titre:Passage texte:Présenter la clé heures:12
/mysteres action:participer numero:7
/mysteres action:autoriser_retour numero:7 cible:@Membre
/mysteres action:retour numero:7
/mysteres action:transmettre numero:8 cible:@Membre
Toute création attend un autre responsable. Les quêtes préalables sont lues
dans les missions existantes. Retour narratif autorisé par le staff ou à
expiration. Une relique est attribuée à son créateur après validation.
Aucune solution n’est envoyée dans un forum.

5. Destins
-----------
/destins action:creer genre:reputation titre:Artisans cible:@Membre texte:Pont réparé
/destins action:valider numero:9
/destins action:contester numero:9 texte:Fait inexact
/destins action:reexaminer numero:9 texte:annuler
/destins action:creer genre:succes titre:Premier voyage cible:@Membre texte:Voyage validé
/destins action:creer genre:etat titre:Fatigue
/destins action:recuperer numero:10
/destins action:creer genre:anniversaire titre:12/03
/destins action:retirer numero:11
/destins action:creer genre:colis cible:@Membre titre:Boîte texte:Contenu narratif
/destins action:accepter numero:12
/intime action:ecrire texte:Souvenir fictif
/intime action:exporter
/intime action:supprimer numero:1
Le titre de réputation est la faction. Le recours accepte maintenir ou annuler.
Courrier et colis sont narratifs, sans objet réel ni transfert d’inventaire.
L’export privé est un fichier Discord en mémoire. La base et ses sauvegardes
doivent rester protégées. Le journal est isolé mais non chiffré sur disque.

6. Ville vivante
-----------------
/vivante action:preparer
/vivante action:valider numero:13
/vivante action:jouer numero:13 heures:24 texte:Lumières éteintes
/vivante action:participer numero:13 texte:Porter une lanterne
/vivante action:lier numero:13 montant:12 titre:Artisans texte:Chapitre du pont
/vivante action:resoudre numero:13 texte:Reconstruction du marché
/vivante action:reconstruire numero:13 texte:Réparer les étals
Le contrôle horaire prépare au plus un projet par semaine de Paris sans annonce.
Le paramètre montant de l’action lier désigne le numéro KuroNet de la scène.
Les effets sont narratifs et volontaires, éteints à la résolution ou à échéance.
Le staff voit le projet, les descriptions d’illustration et la date via voir.

7. Communauté HRP
------------------
/hrp action:creer genre:scene titre:Bal du mois cible:@Partenaire
/hrp action:inviter numero:14 cible:@AutrePartenaire
/hrp action:accepter numero:14
/hrp action:creer genre:concours titre:Costumes texte:Crédits de création
/hrp action:creer genre:parrainage titre:Accueil cible:@Membre
/hrp action:creer genre:award titre:Entraide cible:@Membre
/hrp action:voter numero:14 texte:non
/hrp action:statistiques
/hrp action:situation
/lier_hrp usage:galerie salon:#galerie identifiant:123456789012345678
/hrp action:ressources
Inviter tous les participants avant le dernier accord. Les invités consultent
liste pour accepter ou refuser. Aucun MP. Les noms et les identifiants de
Galerie, Sondages et Recherche de RP doivent être vérifiés ensemble.

Simulation propriétaire
------------------------
Toutes les commandes ci-dessous sont éphémères. Les actions KuroNet et module
sont filtrées par saisie. Si une action ne figure pas parmi les 25 premières
suggestions, saisir son début. Ne pas utiliser les commandes réelles pour tester.
Le parcours rapide conserve la validation des posts par un autre personnage
sans exiger la validation préalable des profils. Exemple de départ :

/test activer
/test creer nom:Alice age:25 race:Elfe metier:Garde
/test kuronet action:profil
/test kuronet action:publier texte:Bal du soir
/test kuronet action:confirmer numero:1
/test creer nom:Bob age:28 race:Elfe metier:Mage
/test kuronet action:profil
/test kuronet action:valider numero:1
/test kuronet action:fil
/test grille
/test module module:ville action:offrir genre:menu titre:Soupe montant:5 stock:2
/test selectionner personnage:Alice
/test argent personnage:Alice montant:100
/test module module:ville action:devis numero:1
/test module module:civique action:creer genre:proposition titre:Parc
/test module module:vivante action:preparer responsable:True
/test desactiver
Le simulateur utilise montant pour le prix, personnage pour la cible fictive et
responsable pour les habilitations. La grille se copie uniquement sur demande,
depuis une connexion en lecture seule. La copie locale peut ensuite être modifiée.
Aucune saisie Discord réelle dans les salons pour tester les avertissements.

Scénario KuroNet strict (nouvelle session, numéros à adapter)
/test activer
/test creer nom:Alice age:25 race:Elfe metier:Garde
/test kuronet action:controle activer:True
/test kuronet action:profil pseudo:alice texte:Chroniques photo:jpeg
/test kuronet action:permissions palais:True
/test creer nom:Bob age:28 race:Elfe metier:Mage
/test kuronet action:permissions responsable:True
/test kuronet action:profils
/test kuronet action:profils pseudo:alice
/test kuronet action:valider_profil pseudo:alice
/test kuronet action:profil pseudo:bob
/test kuronet action:suivre pseudo:alice
/test kuronet action:notifications activer:True
/test selectionner personnage:Alice
/test kuronet action:publier texte:Bal impérial photo:png description:Salle du bal tag:Palais officiel
Cliquer sur Confirmer ou utiliser /test kuronet action:confirmer numero:1.
Annuler par bouton ou action annuler. L’aperçu expire après deux minutes.
/test selectionner personnage:Bob
/test kuronet action:attente
/test kuronet action:voir numero:1
/test kuronet action:valider numero:1
/test kuronet action:boite
/test kuronet action:fil abonnements:True
/test kuronet action:notifications activer:False
/test kuronet action:ne_plus_suivre pseudo:alice
/test kuronet action:masquer pseudo:alice
/test kuronet action:afficher pseudo:alice
/test kuronet action:bloquer pseudo:alice
/test kuronet action:debloquer pseudo:alice
/test kuronet action:reagir numero:1 emoji:coeur robot:True
/test kuronet action:retirer_reaction numero:1 emoji:coeur
/test kuronet action:signaler numero:1 texte:Signalement fictif
/test kuronet action:signalements
/test kuronet action:tendances
/test kuronet action:tags

Les images sont des métadonnées fictives. Formats valides png, jpeg, webp.
Tester les refus avec gif, pdf, taille:5000001, autorisee:False ou sans description.
Les tags sont locaux, jamais lus sur Discord. Le mandat Palais et la modération
sont des attributs fictifs du personnage sélectionné. Les retirer avec
/test kuronet action:permissions palais:False responsable:False
Le contrôle strict est commun à la session. Chaque auteur doit alors avoir
un profil approuvé par un autre personnage habilité. Une modification textuelle
crée une demande distincte. Utiliser son propre numéro pour confirmer puis valider.
/test kuronet action:modifier numero:2 texte:Version corrigée
/test kuronet action:refuser numero:3 responsable:True
/test kuronet action:valider numero:4 panne:apres responsable:True
/test module module:systeme action:redemarrer
/test kuronet action:suspendus responsable:True
/test kuronet action:rapprocher numero:4 responsable:True
La reprise recharge la base fictive dans une nouvelle connexion mémoire et
invalide les anciens boutons. Le processus et la connexion Discord restent intacts.
Panne avant simule l’absence de reçu, apres un envoi ayant laissé une trace,
notification la non-livraison du bulletin. Aucun renvoi lors du rapprochement.
Une véritable fermeture du bot effacerait la simulation.

/test module module:systeme action:modules
/test module module:systeme action:desactiver genre:ville
/test module module:systeme action:activer genre:ville
/test module module:systeme action:permission genre:kuronet texte:send_messages activer:False
Rétablir avec activer:True. Autres permissions : view_channel, embed_links,
send_messages_in_threads, read_message_history, manage_threads.
/test module module:systeme action:tag_obligatoire activer:True
/test module module:systeme action:concurrence genre:stock
Cinq scénarios indépendants à deux connexions SQLite en mémoire : creation,
deplacement, paiement, double_clic, stock. Chacun utilise ses propres personnages.
/test module module:systeme action:expiration texte:1800
Session témoin distincte avec durée en secondes. La session active est conservée.
/test module module:systeme action:unicite personnage:Alice
/test module module:systeme action:lieux
/test module module:systeme action:hors_zone genre:hopital
/test module module:systeme action:acces titre:Banque texte:garde
/test module module:systeme action:roles personnage:Alice texte:garde
/test module module:systeme action:salon_supprime titre:Banque activer:True
/test module module:systeme action:moderation genre:avertir
/test module module:systeme action:configuration genre:fiches titre:ForumFictif
/test module module:systeme action:routage
/test module module:hrp action:lier_hrp genre:galerie titre:Galerie reference:101 responsable:True
Références fictives 101 galerie, 102 sondages, 103 recherche de rp.
/test module module:hrp action:ressources
Pour dissocier mandat et modération, préciser habilite:False responsable:True.
/test meteo fuseau:Europe/Paris rythme:2
/test sms numero:1 texte:Bonjour panne:True
/test fiche personnage:Alice action:modifier race:Félin metier:Médecin
/test fiche personnage:Alice action:ajouter_image image:webp
/test fiche personnage:Alice action:roles
/test fiche personnage:Alice action:publication
/test fiche personnage:Alice action:a_modifier
/test fiche personnage:Alice action:refuser
/test fiche personnage:Alice action:valider
/test fiche personnage:Alice action:archiver
/test module module:systeme action:nouvelle_fiche personnage:Alice titre:Eva
/test fiche personnage:Eva action:archives
/test desactiver
"""


def print_guide():
    print(EXTENSION_GUIDE)
    print("Actions /test kuronet ·",", ".join(LAB_NET_ACTIONS))
    print("Actions /test module module:systeme ·",", ".join(LAB_SYSTEM))
    print("Référence automatique des commandes et choix")
    for cmd in bot.tree.walk_commands():
        if isinstance(cmd,app_commands.Group):
            continue
        if cmd.qualified_name.split()[0] not in {*FORUMS,"test","extension","intime","lier_hrp"}:
            continue
        args=[]
        for param in cmd.parameters:
            choices="/".join(str(c.value) for c in param.choices)
            name=param.name+(":"+choices if choices else "")
            args.append(name if param.required else f"[{name}]")
        print("/"+cmd.qualified_name,*args)
    for name,cid in FORUMS.items():
        print(name,cid)


def main() -> None:
    if sys.argv[1:] == ["--guide"]:
        print_guide()
        return
    if sys.argv[1:] == ["--tests"]:
        run_tests()
    if sys.argv[1:]:
        raise SystemExit("Option inconnue. Utilise --guide, --tests ou lance le bot sans argument.")
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        raise RuntimeError(
            "La variable d'environnement DISCORD_TOKEN est manquante. "
            "Consulte README.md pour configurer le bot."
        )
    bot.run(token)


if __name__ == "__main__":
    main()
