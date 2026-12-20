import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import patch

import bot
from rolevia import Game, Refus, guard, reserve, migrate


class Rolevia(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name)/"test.db"
        replacement = patch.object(bot,"DATABASE_PATH",path)
        replacement.start()
        self.addCleanup(replacement.stop)
        bot.initialize_database()
        self.create(1)
        self.create(2)

    def create(self,user,status="active",guild=1):
        with bot.database_connection() as db:
            if not reserve(db,guild,user):
                raise Refus()
            db.execute("""INSERT INTO characters(guild_id,user_id,name,concept,personality,backstory,status)
                        VALUES(?,?,'Mira','','','',?)""",(guild,user,status))

    def race(self,fn):
        barrier = Barrier(2)
        def run(n):
            barrier.wait(timeout=5)
            try:
                fn(n)
                return True
            except Refus:
                return False
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(run,[3,4])),1)

    def test_creation(self):
        self.race(lambda _:self.create(3,"pending"))
        self.assertRaises(Refus,self.create,3)
        with bot.database_connection() as db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO characters SELECT * FROM characters WHERE user_id=3")
        self.create(3,guild=2)

    def test_move_restart(self):
        with bot.database_connection() as db:
            a = Game(db,1).player(1)
        def move(n):
            with bot.database_connection() as db:
                Game(db,1).move(a,str(n),n)
        self.race(move)
        bot.initialize_database()
        with self.assertRaises(RuntimeError):
            with bot.database_connection() as db:
                game = Game(db,1)
                game.move(game.player(1),"5",5)
                raise RuntimeError("panne")
        with bot.database_connection() as db:
            a = Game(db,1).player(1)
            self.assertIn(a["place"],["3","4"])
            self.assertEqual(a["version"],1)

    def test_pay(self):
        with bot.database_connection() as db:
            game = Game(db,1)
            a,b = game.player(1)["p"],game.player(2)["p"]
            game.credit(a,100)
        def pay(n):
            with bot.database_connection() as db:
                Game(db,1).pay(a,b,70,n,"")
        self.race(pay)
        with bot.database_connection() as db:
            game = Game(db,1)
            self.assertEqual([game.player(i)["money"] for i in [1,2]],[30,70])
            game.pay(a,b,5,"x","")
            for amount in [-1,0,1.5]:
                self.assertRaises(Refus,game.pay,a,b,amount,"y","")
            self.assertRaises(Refus,game.pay,a,a,1,"y","")
            self.assertRaises(Refus,game.pay,a,b,5,"x","")

    def test_death_archive(self):
        with bot.database_connection() as db:
            game = Game(db,1)
            old = game.player(1)["p"]
            game.credit(old,50)
            db.execute("UPDATE characters SET status='archived',staff_notes='Décès' WHERE user_id=1")
            self.assertRaises(Refus,game.player,1)
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE characters SET status='active' WHERE user_id=1")
        self.create(1)
        with bot.database_connection() as db:
            self.assertEqual(Game(db,1).player(1)["money"],0)
            self.assertEqual(db.execute("SELECT persona FROM archives").fetchone()[0],old)

    def test_sms(self):
        with bot.database_connection() as db:
            game = Game(db,1)
            a,b = game.player(1),game.player(2)
            self.assertRaises(Refus,game.sms,a,b)
            a["consent"]=b["consent"]=True
            game.run("INSERT INTO blocks VALUES(?,?,?)",b["p"],a["p"])
            self.assertRaises(Refus,game.sms,a,b)
            game.run("DELETE FROM blocks WHERE g=?")
            game.sms(a,b)
            self.assertRaises(Refus,game.sms,a,b)

    def test_permissions(self):
        guild = SimpleNamespace(id=1)
        member = SimpleNamespace(id=1,guild=guild,roles=[])
        perms = SimpleNamespace(view_channel=True,send_messages=True)
        channel = SimpleNamespace(id=4,name="rue",guild=guild,permissions_for=lambda _:perms)
        with bot.database_connection() as db:
            game = Game(db,1)
            game.run("INSERT INTO rp_channels VALUES(?,4)")
            self.assertRaises(Refus,guard,game,channel,member)
            game.move(game.player(1),"4",1)
            guard(game,channel,member)
            perms.view_channel=False
            self.assertRaises(Refus,guard,game,channel,member)
            perms.view_channel=True
            game.set(1,"roles:4",["7"])
            self.assertRaises(Refus,guard,game,channel,member)
            member.roles=[SimpleNamespace(id=7)]
            guard(game,channel,member)
            game.set(1,"carte","4")
            self.assertRaises(Refus,guard,game,channel,member)

    def test_quest(self):
        with bot.database_connection() as db:
            game = Game(db,1)
            a = game.player(1)["p"]
            self.assertRaises(Refus,game.quest,a,"chemin","accepter","A",1)
            for q,total in [("cle",0),("chemin",30)]:
                for action in ("accepter","progresser","progresser","valider"):
                    game.quest(a,q,action,"A",1)
                self.assertRaises(Refus,game.quest,a,q,"valider","A",1)
                self.assertEqual(game.player(1)["money"],total)

    def test_duplicates(self):
        with sqlite3.connect(":memory:") as db:
            db.execute("CREATE TABLE characters(guild_id,user_id,status)")
            db.executemany("INSERT INTO characters VALUES(1,2,?)",[("pending",),("active",)])
            self.assertRaisesRegex(RuntimeError,"doublons",migrate,db)
            self.assertEqual(db.execute("SELECT count(*) FROM characters").fetchone()[0],2)


    def test_restore(self):
        from migration import copy_database
        folder = bot.DATABASE_PATH.parent
        source,new,restored = [folder/name for name in ("old","new","restored")]
        with sqlite3.connect(source) as db:
            db.execute("CREATE TABLE characters(guild_id INTEGER,user_id INTEGER,status TEXT,PRIMARY KEY(guild_id,user_id))")
            db.execute("INSERT INTO characters VALUES(1,2,'pending')")
        db.close()
        copy_database(source,new,True)
        copy_database(source,restored,False)
        with sqlite3.connect(new) as db:
            self.assertTrue(db.execute("SELECT persona FROM characters").fetchone()[0])
        db.close()
        with sqlite3.connect(restored) as db:
            self.assertEqual(db.execute("SELECT * FROM characters").fetchone(),(1,2,"pending"))
        db.close()

    def test_commands(self):
        import asyncio
        from unittest.mock import AsyncMock
        from rolevia import PREVIEW
        self.assertEqual(len(PREVIEW["lieux"]),8)
        self.assertEqual(len(PREVIEW["ressources"]),4)
        tree = bot.bot.tree
        for command in [*tree.get_commands(),bot.CharacterCommands()]:
            command.to_dict(tree)
        i = SimpleNamespace(guild_id=1,id=123,user=SimpleNamespace(id=1),
                            guild=SimpleNamespace(fetch_member=AsyncMock()),
                            permissions=SimpleNamespace(use_application_commands=True),
                            response=SimpleNamespace(is_done=lambda:False,send_message=AsyncMock(),defer=AsyncMock()))
        async def scenario():
            await tree.get_command("configurer_rp").callback(i,previsualiser=True)
            self.assertIn("Arène",i.response.send_message.await_args.args[0])
            with bot.database_connection() as db:
                self.assertFalse(db.execute("SELECT * FROM rp_channels").fetchall())
                game = Game(db,1)
                game.credit(game.player(1)["p"],100)
            await tree.get_command("payer").callback(i,SimpleNamespace(id=2),10)
            button = i.response.send_message.await_args.kwargs["view"].children[0]
            await button.callback(i)
            await button.callback(i)
            with bot.database_connection() as db:
                self.assertEqual(Game(db,1).player(2)["money"],10)
        asyncio.run(scenario())


    def test_profile_submission(self):
        import asyncio
        from unittest.mock import AsyncMock
        i = SimpleNamespace(guild_id=1,user=SimpleNamespace(id=3,display_name="Alice"),
                            guild=SimpleNamespace(name="Test"),followup=SimpleNamespace(send=AsyncMock()))
        answers = dict(identity="Nom : Alice",daily_life="",story="",personality="")
        with patch.object(bot,"notify_status_change",AsyncMock()) as notify:
            asyncio.run(bot.save_and_send_for_review(i,answers))
            answers["identity"]="Nom : Remplacement"
            asyncio.run(bot.save_and_send_for_review(i,answers))
            notify.assert_awaited_once()
        with bot.database_connection() as db:
            row = db.execute("SELECT name,status FROM characters WHERE user_id=3").fetchone()
            self.assertEqual(tuple(row),("Alice","pending"))

    def test_game_commands(self):
        import asyncio
        import json
        from unittest.mock import AsyncMock
        tree = bot.bot.tree
        i = SimpleNamespace(guild_id=1,id=123,user=SimpleNamespace(id=1),
                            response=SimpleNamespace(is_done=lambda:False,send_message=AsyncMock()))
        with bot.database_connection() as db:
            game = Game(db,1)
            game.set(1,"emplois",{"garde":10,"mage":20})
            game.set(1,"meteo","Brume")
            game.run("UPDATE characters SET profile_data=?2 WHERE guild_id=?1",
                     json.dumps({"daily_life":"**Métier / Études :** Garde, Mage"}))
        async def scenario():
            work = tree.get_command("travail").callback
            with self.assertRaises(Refus):
                await work(i)
            await work(i,"garde")
            with self.assertRaises(Refus):
                await work(i,"mage")
            await tree.get_command("meteo").callback(i)
            self.assertIn("Brume",i.response.send_message.await_args.args[0])
            self.assertTrue(i.response.send_message.await_args.kwargs["ephemeral"])
        asyncio.run(scenario())

