"""Recette Rolevia hors ligne. Exécution recommandée : python -B bot.py --tests."""
import asyncio
import sqlite3
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from threading import Barrier
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

import discord
import bot as b


class Simulation(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.key = b.AUTHORIZED_GUILD_ID, 901
        self.i = NS(id=0, guild_id=self.key[0], guild=NS(id=self.key[0], owner_id=901),
                    user=NS(id=901), data={"name":"test"}, response=NS(
                        is_done=lambda:False, send_message=AsyncMock(), edit_message=AsyncMock()))
        self.enterContext(patch.object(b,"database_connection",side_effect=AssertionError("base interdite")))
        self.enterContext(patch.object(b.bot.http,"request",side_effect=AssertionError("réseau interdit")))
        await b.start_test.callback(self.i)
        self.addCleanup(self.close_lab)
        self.clock=1800000000.0
        self.enterContext(patch.object(b.Sandbox,"now",lambda g:self.clock+g.get("avance",0)))
        for name in ("Alice","Lucas","Ren","Mia"):
            await self.call("creer",nom=name,age=25,race="Félin",metier="Garde")
            await self.net("profil")
        await self.select("Alice")
        await self.call("argent",personnage="Alice",montant=300)

    @property
    def g(self):
        return b.labs[self.key]

    def close_lab(self):
        if self.key in b.labs:
            b.stop_lab(self.key,self.g)

    async def call(self, cmd, **kw):
        self.i.id+=1
        await b.test_group.get_command(cmd).callback(self.i,**kw)
        reply=self.i.response.send_message.await_args
        self.assertTrue(reply.kwargs["ephemeral"])
        self.assertTrue(reply.args[0].startswith(b.TEST_LABEL))
        return reply.args[0]

    async def net(self, action, n=None, **kw):
        return await self.call("kuronet",action=action,numero=n,**kw)

    async def system(self,action,**kw):
        return await self.call("module",module="systeme",action=action,**kw)

    async def select(self,name):
        await self.call("selectionner",personnage=name)

    async def submit(self,name="Alice",parent=None,original=None,text="Texte confidentiel",**kw):
        await self.select(name)
        action="modifier" if original else "commenter" if parent else "publier"
        await self.net(action,original or parent,texte=text,**kw)
        n=self.g.db.execute("SELECT max(id) FROM kn_posts").fetchone()[0]
        await self.net("confirmer",n)
        await self.select("Ren")
        await self.net("valider",n,responsable=True)
        return n

    def button(self,index=0):
        return self.i.response.send_message.await_args.kwargs["view"].children[index]

    async def click(self,button):
        await button.callback(self.i)
        return self.i.response.send_message.await_args.args[0]


class KuroNet(Simulation):
    async def test_retrait_auteur_double_et_fil_abonne(self):
        await self.select("Lucas")
        await self.net("suivre",pseudo="alice")
        await self.net("notifications")
        n=await self.submit(photo="jpeg",description="Photo privée")
        other=await self.submit(text="Indépendante")
        await self.select("Lucas")
        self.assertIn("Texte confidentiel",await self.net("fil",abonnements=True))
        self.assertIn("nº 1",await self.net("boite"))
        await self.net("reagir",n)
        with self.assertRaisesRegex(b.Refus,"auteur"):
            await self.net("retirer",n)
        await self.select("Alice")
        await self.net("retirer",n)
        with self.assertRaisesRegex(b.Refus,"déjà été retirée"):
            await self.net("retirer",n)
        self.assertEqual(self.g.db.execute("SELECT count(*) FROM lab_receipts WHERE id=?",(n,)).fetchone()[0],2)
        for name in ("Lucas","Alice","Ren","Mia"):
            await self.select(name)
            if name=="Mia":
                await self.net("bloquer",pseudo="alice")
            for action,kw in (("voir",{"responsable":name=="Ren"}),("commenter",{"texte":"essai"}),
                              ("modifier",{"texte":"essai"}),("reagir",{})):
                with self.assertRaises(b.Refus):
                    await self.net(action,n,**kw)
            for action,kw in (("fil",{}),("fil",{"abonnements":True}),("boite",{}),("tendances",{"responsable":True})):
                result=await self.net(action,**kw)
                self.assertNotIn("Texte confidentiel",result)
                self.assertNotIn("nº 1",result)
        self.assertEqual(b.post(self.g,other)["body"],"Indépendante")
        self.assertEqual(tuple(self.g.db.execute("SELECT body,photo,alt FROM kn_posts WHERE id=?",(n,)).fetchone()),("","",""))

    async def test_retrait_moderation_apres_revision_et_commentaires(self):
        n=await self.submit()
        rev=await self.submit(original=n,text="version corrigée")
        comment=await self.submit("Lucas",parent=n)
        await self.submit("Lucas",original=comment,text="nouveau commentaire")
        await self.net("retirer",n,responsable=True)
        for ref in (n,rev,comment,4):
            with self.assertRaises(b.Refus):
                await self.net("voir",ref,responsable=True)
        self.assertFalse(b.trends(self.g))
        self.assertEqual(self.g.db.execute("SELECT count(*) FROM kn_posts WHERE body<>''").fetchone()[0],0)

    async def test_commentaire_modifie_retrait_auteur_et_moderateur(self):
        n=await self.submit()
        for reviewer in ("Lucas","Ren"):
            comment=await self.submit("Lucas",parent=n)
            await self.submit("Lucas",original=comment,text="message révisé")
            await self.select(reviewer)
            await self.net("retirer",comment,responsable=reviewer=="Ren")
            with self.assertRaisesRegex(b.Refus,"commentaire a déjà"):
                await self.net("retirer",comment,responsable=reviewer=="Ren")
            self.assertNotIn("révisé",await self.net("voir",n))

    async def test_panne_retrait_et_rapprochement(self):
        n=await self.submit()
        await self.net("retirer",n,responsable=True,panne="avant")
        with self.assertRaisesRegex(b.Refus,"introuvable"):
            await self.net("rapprocher",n,responsable=True)
        other=await self.submit()
        await self.net("retirer",other,responsable=True,panne="apres")
        await self.system("redemarrer")
        await self.net("rapprocher",other,responsable=True)
        with self.assertRaises(b.Refus):
            await self.net("voir",other,responsable=True)

    async def test_suppression_native_auteur_ordinaire_bloque_moderateur(self):
        for action in ("supprimer_message","supprimer_fil"):
            n=await self.submit()
            child=await self.submit("Lucas",parent=n)
            await self.net(action,n,responsable=True)
            for name in ("Alice","Ren","Lucas","Mia"):
                await self.select(name)
                for ref in (n,child):
                    with self.assertRaises(b.Refus):
                        await self.net("voir",ref,responsable=name=="Ren")

    async def test_blocage_bilateral_reactions_et_notifications(self):
        await self.select("Lucas")
        await self.net("suivre",pseudo="alice")
        await self.net("notifications")
        n=await self.submit()
        other=await self.submit("Lucas",text="Deuxième")
        await self.select("Lucas")
        await self.net("reagir",n)
        self.assertEqual(b.trends(self.g)[0]["score"],1)
        await self.net("bloquer",pseudo="alice")
        self.assertFalse(b.trends(self.g))
        for name,ref in (("Alice",other),("Lucas",n)):
            await self.select(name)
            with self.assertRaisesRegex(b.Refus,"blocage"):
                await self.net("reagir",ref)
        await self.net("debloquer",pseudo="alice")
        self.assertFalse(b.trends(self.g))
        self.assertNotIn("Texte confidentiel",await self.net("fil",abonnements=True))
        self.assertIn("Aucune notification",await self.net("boite"))
        await self.net("reagir",n)
        self.assertEqual(b.trends(self.g)[0]["score"],1)

    async def test_tendances_deduplication_commentaire_et_date_limite(self):
        n=await self.submit()
        comment=await self.submit("Lucas",parent=n)
        await self.select("Lucas")
        for emoji in ("coeur","etoile"):
            await self.net("reagir",n,emoji=emoji)
        await self.select("Alice")
        await self.net("reagir",n)
        await self.select("Mia")
        await self.net("reagir",comment,robot=True)
        self.assertEqual(b.trends(self.g)[0]["score"],1)
        await self.net("reagir",comment)
        self.assertEqual(b.trends(self.g)[0]["score"],2)
        await self.net("bloquer",pseudo="lucas")
        with self.assertRaises(b.Refus):
            await self.net("reagir",comment)
        self.assertEqual(b.trends(self.g)[0]["score"],1)
        self.clock+=604800
        self.assertFalse(b.trends(self.g))

    async def test_limites_champs_et_formats(self):
        for bad,why in (("a,b,c,d","Trois"),("a"*65,"24"),("a,,b","vide"),("!!!","invalide"),("de ux","interdits")):
            with self.assertRaisesRegex(b.Refus,why):
                await self.net("publier",texte="Test",mots=bad)
        self.assertEqual(b.keywords_for("A,a,b,c"),["a","b","c"])
        with self.assertRaisesRegex(b.Refus,"250.*500.*250"):
            await self.net("profil",texte="X"*500)
        for fmt in ("png","jpeg","webp"):
            await self.net("publier",texte="Test",photo=fmt,description="test",taille=5000000)
            with self.assertRaises(b.Refus):
                await self.net("publier",texte="Test",photo=fmt,description="test",taille=5000001)
        await self.net("confirmer",1)
        self.assertNotIn("None",await self.net("voir",1))

    async def test_permissions_par_operation(self):
        for right in {r for rights in b.SIM_PERMISSIONS.values() for r in rights} | {"view_channel"}:
            await self.system("permission",genre="kuronet",texte=right,activer=False)
            for op,rights in b.SIM_PERMISSIONS.items():
                with self.subTest(op=op,right=right):
                    if right in rights or right=="view_channel":
                        with self.assertRaisesRegex(b.Refus,right):
                            await self.system("verifier_permission",genre=op)
                    else:
                        await self.system("verifier_permission",genre=op)
            await self.system("permission",genre="kuronet",texte=right,activer=True)

    async def test_lecture_locale_sans_historique_texte_sans_embed(self):
        for right in ("read_message_history","embed_links","manage_threads"):
            await self.system("permission",genre="kuronet",texte=right,activer=False)
        n=await self.submit()
        self.assertIn("Texte confidentiel",await self.net("voir",n))
        with self.assertRaisesRegex(b.Refus,"read_message_history"):
            await self.net("retirer",n,responsable=True)

class Paiements(Simulation):
    async def request(self):
        await self.call("payer",personnage="Lucas",montant=200)
        return self.button()

    def balances(self,expected=300):
        row=self.g.db.execute("SELECT SUM(money) FROM players").fetchone()
        self.assertEqual(row[0],expected)
        return [r[0] for r in self.g.db.execute("SELECT money FROM players ORDER BY number LIMIT 2")]

    async def test_confirmation_immediate_double_clic_et_boutons(self):
        button=await self.request()
        await asyncio.gather(button.callback(self.i),button.callback(self.i))
        self.assertEqual(self.balances(),[100,200])
        self.assertTrue(all(c.disabled for c in button.view.children))
        self.assertIn("déjà",await self.click(button))

    async def test_juste_avant_limite(self):
        button=await self.request()
        self.clock+=59.999
        await self.click(button)
        self.assertEqual(self.balances(),[100,200])

    async def test_limite_exacte_et_depassements(self):
        for delta in (60,61,3600,169*3600):
            with self.subTest(delta=delta):
                button=await self.request()
                if delta>=3600:
                    await self.call("avancer",heures=delta//3600)
                else:
                    self.clock+=delta
                self.assertIn(b.PAY_EXPIRED,await self.click(button))
                await self.click(button)
                self.assertEqual(self.balances(),[300,0])
        self.assertEqual(self.g.db.execute("SELECT count(*) FROM payment_requests WHERE state='expiré'").fetchone()[0],4)

    async def test_multiplicateur_et_duree_configurable(self):
        await self.call("meteo",rythme=0)
        await self.system("expiration_paiement",texte="10")
        button=await self.request()
        self.clock+=10
        self.assertIn(b.PAY_EXPIRED,await self.click(button))
        self.assertEqual(self.balances(),[300,0])

    async def test_annulation_persistante(self):
        button=await self.request()
        view=button.view
        await self.click(view.children[1])
        with self.assertRaisesRegex(b.Refus,"déjà"):
            with self.g.db:
                b.decide_payment(self.g,901,view.ref,view.expected,True)
        self.assertEqual(self.balances(),[300,0])

    async def test_utilisateur_et_personnage_differents(self):
        button=await self.request()
        self.i.user.id=999
        self.assertIn("autre utilisateur",await self.click(button))
        self.i.user.id=901
        await self.select("Lucas")
        self.assertIn(b.SWITCHED,await self.click(button))
        self.assertEqual(self.balances(),[300,0])

    async def test_redemarrage_ancienne_demande_et_nouvelle_session(self):
        button=await self.request()
        await self.system("redemarrer")
        self.assertIn(b.STALE,await self.click(button))
        with self.assertRaisesRegex(b.Refus,"ancienne session"):
            with self.g.db:
                b.decide_payment(self.g,901,button.view.ref,button.view.expected,True)
        self.assertEqual(self.balances(),[300,0])
        await self.call("desactiver")
        await b.start_test.callback(self.i)
        self.assertIn(b.STALE,await self.click(button))

    async def test_deces_destinataire(self):
        button=await self.request()
        await self.call("fiche",personnage="Lucas",action="deces")
        await self.click(button)
        self.assertEqual(self.balances(),[300,0])

    async def test_archive_emetteur(self):
        button=await self.request()
        await self.call("fiche",personnage="Alice",action="archiver")
        await self.click(button)
        self.assertEqual(self.balances(),[300,0])

    async def test_baisse_solde(self):
        button=await self.request()
        await self.call("argent",personnage="Alice",montant=150)
        self.assertIn("insuffisant",await self.click(button))
        self.assertEqual(self.balances(150),[150,0])

    async def test_concurrence_deux_connexions(self):
        uri=f"file:/roletest-{uuid.uuid4().hex}?vfs=memdb"
        barrier=Barrier(2)
        with closing(sqlite3.connect(uri,uri=True)) as db:
            self.g.db.backup(db)
            db.row_factory=sqlite3.Row
            with db:
                g=b.Game(db,self.key[0])
                a,c=g.player(1),g.player(2)
                b.prepare_payment(g,1,a,c,200,"unique")
            def worker(_):
                with closing(sqlite3.connect(uri,uri=True)) as conn:
                    conn.row_factory=sqlite3.Row
                    barrier.wait(timeout=3)
                    try:
                        with conn:
                            b.decide_payment(b.Game(conn,self.key[0]),1,"unique",(a["p"],c["p"],200),True)
                        return True
                    except b.Refus as exc:
                        self.assertEqual(str(exc),b.DONE)
                        return False
            with ThreadPoolExecutor(2) as pool:
                self.assertEqual(sum(pool.map(worker,range(2))),1)
            self.assertEqual([g.player(n)["money"] for n in (1,2)],[100,200])

    async def test_devis_expire_et_offre_fermee(self):
        await self.select("Lucas")
        await self.call("module",module="ville",action="offrir",genre="menu",titre="Repas",montant=30)
        await self.select("Alice")
        await self.call("module",module="ville",action="devis",numero=1)
        button=self.button()
        self.clock+=120
        self.assertIn(b.EXPIRED,await self.click(button))
        await self.call("module",module="ville",action="devis",numero=1)
        button=self.button()
        await self.select("Lucas")
        await self.call("module",module="ville",action="fermer",numero=1)
        await self.select("Alice")
        self.assertIn("fermée",await self.click(button))
        self.assertEqual(self.balances(),[300,0])


class DureesEtConfidentialite(Simulation):
    async def test_evenement_joue_expire_puis_resolu(self):
        async def event(action,**kw):
            return await self.call("module",module="vivante",action=action,numero=1,responsable=True,**kw)
        await event("preparer")
        await event("valider")
        await event("jouer",heures=12,texte="Effet soleil")
        await event("participer",texte="Oui")
        self.assertIn("Effet soleil",await event("voir"))
        self.clock+=43200
        for action in ("voir","liste"):
            result=await event(action)
            self.assertIn("Effet temporaire terminé",result)
            self.assertNotIn("Effet soleil",result)
        with self.assertRaises(b.Refus):
            await event("participer",texte="Non")
        await event("resoudre",texte="Fin")
        self.assertIn("résolu",await event("voir"))

    async def test_eclipse_et_portail(self):
        async def myst(action,n,**kw):
            return await self.call("module",module="mysteres",action=action,numero=n,**kw)
        for k in ("eclipse","portail"):
            await myst("creer",0,genre=k,titre="Lune",texte="Brume",heures=12)
        await self.select("Ren")
        for n in (1,2):
            await myst("valider",n,responsable=True)
            await myst("participer",n)
        self.clock+=43199.99
        self.assertIn("01 s",await myst("voir",1))
        self.clock+=0.01
        for action in ("voir","liste"):
            self.assertIn("Éclipse expirée",await myst(action,1))
        self.assertNotIn("Brume",await myst("voir",1))
        with self.assertRaises(b.Refus):
            await myst("participer",1)
        await myst("retour",2)

    async def test_invitations_et_votes(self):
        for idx,(module,kind) in enumerate((("destins","colis"),("destins","courrier"),("hrp","parrainage"),
                                           ("hrp","award"),("hrp","scene"),("hrp","concours"),("civique","proposition")),1):
            await self.select("Alice")
            await self.call("module",module=module,action="creer",genre=kind,titre="Test",texte="Crédits",
                            personnage="Lucas",heures=1)
            self.clock+=3600
            await self.select("Lucas")
            with self.subTest(kind=kind), self.assertRaisesRegex(b.Refus,"expir"):
                await self.call("module",module=module,numero=idx,texte="oui",
                                action="voter" if kind in ("concours","proposition") else "accepter")

    async def test_autocompletion_complete(self):
        for module in (None,"systeme","ville",*b.MODULE_ACTIONS):
            self.i.namespace=NS(module=module)
            fn=b.lab_module_actions if module else b.lab_net_choices
            names=b.module_choices(module) if module else b.LAB_NET_ACTIONS
            self.assertLessEqual(len(await fn(self.i,"")),25)
            self.assertEqual(await fn(self.i,"inconnu_xyz"),[])
            for name in names:
                for query in (name.upper(),name.replace("_"," "),name[:max(len(name)-1,3)]):
                    self.assertIn(name,[x.value for x in await fn(self.i,query)])
        self.assertEqual((await b.lab_net_choices(self.i,"RÉAGIR"))[0].value,"reagir")
        self.i.user.id+=1
        self.assertEqual(await b.lab_net_choices(self.i,"voir"),[])
        self.assertEqual(len(b.test_group.commands),25)

    async def test_incident_sans_contenu(self):
        with patch.object(b,"kn_profile",side_effect=RuntimeError("SECRET_SIMULATION_ALICE_7842")):
            with self.assertLogs(b.logger,level="ERROR") as log:
                result=await self.net("profil")
        self.assertIn("référence",result)
        report=await self.system("rapport")
        self.assertIn("incident",report)
        self.assertNotIn("SECRET_SIMULATION_ALICE_7842",result+str(log.output)+report)
        self.assertIn("incidents 1",await self.system("diagnostic"))

    async def test_isolation_serveur_et_migration(self):
        n=await self.submit()
        other=b.Game(self.g.db,888)
        with self.assertRaises(b.Refus):
            b.post(other,n)
        with self.assertRaises(b.Refus):
            other.player(1)
        b.migrate(self.g.db)
        b.migrate(self.g.db)
        self.assertEqual(b.post(self.g,n)["p"],self.g.actor("Alice")["p"])
        self.assertEqual(self.g.db.execute("PRAGMA integrity_check").fetchone()[0],"ok")

    async def test_rapport_prive(self):
        markers=("SECRET_SIMULATION_ALICE_7842","CONFIDENTIEL_CASIER_7842","SECRET_MYSTERE_7842",
                 "OBJET_CONFIDENTIEL_7842","SMS_PERDU_7842","Signalement confidentiel fictif","Examiner le pont")
        await self.call("module",module="destins",action="ecrire",texte=markers[0])
        for module,kind,index in (("civique","casier",1),("mysteres","secret",2),("destins","colis",3)):
            await self.call("module",module=module,action="creer",genre=kind,titre="Test",texte=markers[index],
                            personnage="Lucas",responsable=True)
        await self.call("telephone",action="activer")
        await self.select("Lucas")
        await self.call("telephone",action="activer")
        await self.call("sms",personnage="Alice",texte=markers[4],panne=True)
        n=await self.submit()
        await self.net("signaler",n,texte=markers[5])
        await self.call("module",module="civique",action="creer",genre="enquete",titre="Test",responsable=True)
        await self.call("module",module="civique",action="piste",numero=4,personnage="Lucas",texte=markers[6],responsable=True)
        output=await self.system("diagnostic")+await self.call("journal")
        output+=await self.call("module",module="hrp",action="statistiques")
        pages=(len(self.g.metrics)+11)//12
        for page in range(1,pages+1):
            output+=await self.system("rapport",page=page)
        for marker in markers:
            self.assertNotIn(marker,output)
        await self.system("redemarrer")
        self.assertIn("Intégrité SQLite · OK",await self.system("rapport"))


class VilleEtMonde(Simulation):
    async def test_quatre_baux_et_remplacement(self):
        g=self.g
        n=b.city_offer(g,g.actor(),"location","Chambre",5,4,"logement")
        for nom in ("Tom","Lina"):
            await self.call("creer",nom=nom,age=25,race="Elfe",metier="Garde")
        for nom in ("Tom","Lucas","Mia","Ren","Lina"):
            await self.call("argent",personnage=nom,montant=10)
        for nom in ("Tom","Lucas","Mia","Ren"):
            b.purchase(g,g.actor(nom),n,1,5,nom)
        with self.assertRaises(b.Refus):
            b.purchase(g,g.actor("Lina"),n,1,5,"Lina")
        self.assertEqual(g.actor("Lina")["money"],10)
        b.city_action(g,g.actor("Tom"),"quitter","fin",numero=n)
        with self.assertRaises(b.Refus):
            b.city_action(g,g.actor("Tom"),"quitter","bis",numero=n)
        b.purchase(g,g.actor("Lina"),n,1,5,"Lina")
        self.assertEqual(b.item(g,"ville",n)["data"]["stock"],0)
        self.assertEqual(g.actor("Alice")["money"],325)

    async def test_reservations_et_fete(self):
        g=self.g
        start=g.actor("Ren")["money"]
        for genre in ("bus","train","taxi","jeu"):
            n=b.city_offer(g,g.actor("Ren"),genre,"Billet",5,1,"offre-"+genre)
            b.purchase(g,g.actor(),n,1,5,genre)
            self.assertIsNone(g.actor()["place"])
        self.assertEqual(g.actor()["money"],280)
        self.assertEqual(g.actor("Ren")["money"],start+20)

    async def test_des_bornes(self):
        with patch.object(b.secrets,"randbelow",side_effect=[0,19]):
            self.assertIn("= 18",await self.call("de",faces=20,nombre=2,modificateur=-3))

    async def test_meteo_persistante(self):
        await self.call("meteo",meteo="Bruine",fuseau="Europe/Paris",rythme=2)
        await self.system("redemarrer")
        self.assertIn("Bruine",await self.call("meteo"))
