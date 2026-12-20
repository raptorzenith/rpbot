import json
import tempfile
import unittest
from pathlib import Path
from typing import cast
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import bot


class FakeMessage:
    def __init__(self, message_id: int):
        self.id = message_id
        self.content = ""
        self.deleted = False

    async def edit(self, content: str, **kwargs: object) -> None:
        self.content = content

    async def delete(self) -> None:
        self.deleted = True


class FakeTextChannel:
    def __init__(self):
        self.id = 10
        self.mention = "<#10>"
        self.guild = SimpleNamespace(id=1,get_role=lambda _: None)
        self.messages = {
            100: FakeMessage(100),
            200: FakeMessage(200),
        }
        self.next_message_id = 300

    async def fetch_message(self, message_id: int) -> FakeMessage:
        return self.messages[message_id]

    async def send(self, content: str, **kwargs: object) -> FakeMessage:
        message = FakeMessage(self.next_message_id)
        message.content = content
        self.messages[message.id] = message
        self.next_message_id += 1
        return message


class ProfilePublicationTests(unittest.IsolatedAsyncioTestCase):
    async def test_new_publication_returns_continuation_message_ids(self):
        channel = FakeTextChannel()
        member = cast(
            bot.discord.Member,
            SimpleNamespace(id=2, mention="<@2>"),
        )
        interaction = cast(
            bot.discord.Interaction,
            SimpleNamespace(guild_id=1,guild=channel.guild),
        )
        continuation_ids = []

        with (
            patch.object(bot.discord, "TextChannel", FakeTextChannel),
            patch.object(bot.bot, "get_channel", return_value=channel),
        ):
            channel_id, message_id, _ = await bot.publish_profile_to_channel(
                interaction,
                10,
                "Mira",
                {"story": "Une histoire " * 250},
                member,
                "active",
                member,
                "2026-12-15T00:00:00+00:00",
                None,
                continuation_ids,
            )

        self.assertEqual((channel_id, message_id), (10, 300))
        self.assertEqual(continuation_ids, [301, 302])

    async def test_validation_edits_existing_post_after_profile_change(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            database_path = Path(temporary_directory) / "test.sqlite3"
            with patch.object(bot, "DATABASE_PATH", database_path):
                bot.initialize_database()
                with bot.database_connection() as connection:
                    connection.execute(
                        """
                        INSERT INTO characters (
                            guild_id, user_id, name, concept, personality, backstory,
                            status, profile_data, publication_channel_id,
                            publication_message_id, publication_extra_message_ids
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            1,
                            2,
                            "Mira",
                            "Mage",
                            "",
                            "",
                            "active",
                            json.dumps({
                                "identity": "**Prénom :** Mira",
                                "story": "Ancienne histoire",
                            }),
                            10,
                            100,
                            "[200]",
                        ),
                    )

                channel = FakeTextChannel()
                member = SimpleNamespace(
                    id=2,
                    mention="<@2>",
                    display_name="Joueur",guild=channel.guild,
                )
                edit_interaction = SimpleNamespace(
                    guild_id=1,
                    guild=SimpleNamespace(name="Serveur RP",get_role=lambda _: None),
                    user=member,
                    followup=SimpleNamespace(send=AsyncMock()),
                )
                interaction = SimpleNamespace(
                    guild_id=1,
                    guild=SimpleNamespace(name="Serveur RP",get_role=lambda _: None),
                    user=SimpleNamespace(
                        id=3,
                        display_name="Staff",
                        mention="<@3>",
                    ),
                    response=SimpleNamespace(defer=AsyncMock()),
                    followup=SimpleNamespace(send=AsyncMock()),
                )
                publish_new_post = AsyncMock()

                with (
                    patch.object(
                        bot,
                        "notify_status_change",
                        AsyncMock(return_value=(True, True)),
                    ),
                    patch.object(
                        bot,
                        "update_profile_status_message",
                        AsyncMock(return_value=True),
                    ),
                ):
                    with bot.database_connection() as connection:
                        character = connection.execute(
                            """
                            SELECT * FROM characters
                            WHERE guild_id = ? AND user_id = ?
                            """,
                            (1, 2),
                        ).fetchone()
                    await bot.save_edited_profile_for_review(
                        edit_interaction,
                        character,
                        {
                            "identity": "**Prénom :** Mira",
                            "story": "Nouvelle histoire",
                        },
                    )

                with (
                    patch.object(bot.discord, "TextChannel", FakeTextChannel),
                    patch.object(bot.bot, "get_channel", return_value=channel),
                    patch.object(bot, "publish_profile_to_channel", publish_new_post),
                    patch.object(
                        bot,
                        "notify_status_change",
                        AsyncMock(return_value=(True, True)),
                    ),
                    patch.object(
                        bot,
                        "assign_profile_roles",
                        AsyncMock(return_value=([], [], [])),
                    ),
                ):
                    await bot.CharacterCommands()._set_status(
                        interaction,
                        member,
                        "active",
                    )

                publish_new_post.assert_not_awaited()
                self.assertIn("Nouvelle histoire", channel.messages[100].content)
                self.assertIn("<@2>", channel.messages[100].content)
                self.assertTrue(channel.messages[200].deleted)
                with bot.database_connection() as connection:
                    character = connection.execute(
                        """
                        SELECT status, publication_message_id,
                            publication_extra_message_ids
                        FROM characters
                        WHERE guild_id = ? AND user_id = ?
                        """,
                        (1, 2),
                    ).fetchone()
                self.assertEqual(character["status"], "active")
                self.assertEqual(character["publication_message_id"], 100)
                self.assertEqual(character["publication_extra_message_ids"], "[]")


if __name__ == "__main__":
    unittest.main()
