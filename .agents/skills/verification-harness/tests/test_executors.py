"""Exercise the real verify wrappers in temporary repositories, without launching T3."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE/"scripts"))
import runner
from adapters import executors, qa_render
from adapters.native_gate import save,digest
from evaluator import inspect_task


class Integration(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.addCleanup(os.chdir,Path.cwd())
        os.chdir(self.root)
        self.spec=self.root/"spec.json"
        self.task={"checks":{}}
        self.config=dict(mode="verify",candidate="fixture",environment="test",files=["engine/Example.cpp"])
        self.repo=self.root/"jnunity"
        self.repo.mkdir()
        (self.repo/"Example.cpp").write_text("sample")
        self.project=self.root/"Project-T3"
        (self.project/"client/Packages").mkdir(parents=True)

    def start(self,**changes):
        self.config.update(changes)
        save(self.spec,self.config)
        runner.register(self.task,self.spec,self.root/"results")

    def execute(self,only=None):
        runner.execute(self.task,self.root/"results",only)
        return self.task["harness"]["last"]

    def test_snapshot_and_log(self):
        def git(*args):
            proc=subprocess.run(["git","-C",self.repo,*args],capture_output=True)
            self.assertEqual(proc.returncode,0,proc.stderr)
        git("init")
        git("add","Example.cpp")
        git("-c","user.email=test@example.org","-c","user.name=Test","commit","-m","fixture")
        (self.repo/"Example.cpp").write_text("new")
        Path("log").write_text("DONE")
        self.start(git=dict(engine=dict(root="jnunity")),snapshot=True,
            logs=[dict(file="log",pattern=["DONE"],forbid=["ERROR"])])
        result=self.execute()
        self.assertTrue(result["ok"],result)
        self.assertFalse(inspect_task(self.task)["ready"])
        Path("log").write_text("DONE ERROR")
        self.assertEqual(inspect_task(self.task)["checks"]["VH.logs"]["state"],"stale")
        self.assertFalse(self.execute()["ok"])
        (self.repo/"new-file").write_text("changed")
        self.assertTrue(runner.status(self.task)["hold"])

    @unittest.skipUnless(os.name=="nt" and shutil.which("pwsh"),"Windows wrappers")
    def test_shared_build_and_unity_wrappers(self):
        # Fixture binaries implement only the external process contract. No Unity installation used.
        compiler=Path(os.environ["SystemRoot"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        if not compiler.exists():
            self.skipTest("C# compiler unavailable")
        local=self.project/"UnityStart_test_local.bat"
        local.write_bytes(b"existing")
        (self.project/"UnityStart_win.bat").write_bytes(
            b'@echo off\r\ncd /D %~dp0\r\nset PROJ_DIR=client\r\n'
            b'set COMMON_CONFIG=-logFile %PROJ_DIR%/logs/Editor.log\r\n'
            b'start /b unity\\WindowsEditor\\Unity.exe %COMMON_CONFIG%\r\nexit\r\n')
        source=self.root/"Fake.cs"
        source.write_text(r"""
using System;
using System.IO;
class Fake {
 static int Main(string[] a) {
  var p = a[Array.IndexOf(a, "-testPlatform")+1].ToLower();
  if (a[Array.IndexOf(a,"-testFilter")+1]=="Red") {
   File.WriteAllText(a[Array.IndexOf(a,"-logFile")+1],"Test run completed. Exiting with code 2");
   File.WriteAllText(a[Array.IndexOf(a,"-testResults")+1],
    "<test-run result='Failed' total='1' failed='1'><test-case fullname='Fixture.editmode' result='Failed'><failure><message>expected crash</message></failure></test-case></test-run>");
   return 2;
  }
  File.WriteAllText(a[Array.IndexOf(a,"-logFile")+1],"Test run completed. Exiting with code 0 "+p);
  File.WriteAllText(a[Array.IndexOf(a,"-testResults")+1],
    "<test-run result='Passed' total='1' passed='1' failed='0' skipped='0' inconclusive='0'><test-case fullname='Fixture."+p+"' result='Passed'/></test-run>");
  return 0;
 }
}""")
        subprocess.run([compiler,"/nologo","/out:jnunity/Fake.exe",source],check=True,capture_output=True)
        exe=executors.built_editor()
        exe.parent.mkdir(parents=True)
        (self.repo/"jam.bat").write_text('@echo off\nif not "%1"=="WinEditor" exit /b 4\n'
            'if not "%*"=="WinEditor -sCONFIG=release" exit /b 5\ncopy /Y Fake.exe build\\WindowsEditor\\x64\\Release\\Unity.exe\nexit /b 0\n')
        self.start(required=["editmode","playmode"],build=True,allow_temp_launcher=True,nunit={
            k:dict(run=True,editor=str(exe),filter="Fixture",expected=["Fixture."+k]) for k in ["editmode","playmode"]})
        result=self.execute()
        self.assertTrue(result["ok"],result)
        self.assertEqual(list(result["results"]),["compile","editmode","playmode"])
        for key in ("editmode","playmode"):
            rec=json.loads((Path(result["attempt"])/key/"receipt.json").read_text())
            self.assertEqual(rec["editor_sha256"],digest(exe))
        self.assertEqual(local.read_bytes(),b"existing")
        xml=self.root/"red"
        red={"failures":{"Fixture.editmode":"expected crash"}}
        before=dict(self.config,candidate="before",nunit={"editmode":dict(
            run=True,editor=str(exe),filter="Red",expected=["Fixture.editmode"],red=red)})
        save(self.root/"control.json",before)
        proc=subprocess.run([sys.executable,"-B",HERE/"scripts/harness.py","nunit-control",
            "control.json","editmode",xml],capture_output=True)
        self.assertEqual(proc.returncode,0,proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["exit_code"],2)
        self.assertEqual(local.read_bytes(),b"existing")
        exe.write_text("changed")
        self.assertEqual(inspect_task(self.task)["checks"]["VH.compile"]["state"],"stale")

    def test_package_lock(self):
        folder=self.root/"pkg"
        folder.mkdir()
        base=self.project/"client/Packages"
        url="file:"+folder.as_posix()
        save(base/"manifest.json",dict(dependencies={"com.a":url}))
        with patch.object(executors,"overrides",return_value={"com.a":folder}):
            for value in [url,"file:../wrong"]:
                save(base/"packages-lock.json",dict(dependencies={"com.a":dict(source="local",version=value)}))
                if value==url:
                    self.assertEqual(executors.packages({})[0]["com.a"],url)
                else:
                    with self.assertRaises((ValueError,OSError)):
                        executors.packages({})

    def test_only_screen_clear_is_accepted(self):
        proc=subprocess.CompletedProcess([],0,'{"status":"SCREEN_CLEAR"}','')
        with patch.object(subprocess,"run",return_value=proc):
            screen=executors.tool("screen")
            self.assertEqual(runner.external(self.root,screen)["status"],"SCREEN_CLEAR")
            with self.assertRaises(ValueError):
                runner.external(self.root,runner.PROOF)
            proc.stdout='{"status":"CHECK"}'
            with self.assertRaises(ValueError):
                runner.external(self.root,screen)

    def test_live_actions_forbidden_in_replay(self):
        for option in ["launch","build","packages","snapshot"]:
            with self.assertRaises(ValueError):
                runner.select(dict(self.config,mode="replay",**{option:True}))
        with self.assertRaises(ValueError):
            runner.select(dict(self.config,mode="replay",required=["editmode"],nunit=dict(editmode={"run":True})))
        for legacy in ("p0","t3"):
            with self.assertRaisesRegex(ValueError,"top-level keys"):
                runner.select(dict(self.config,**{legacy:{}}))

    def test_route_and_diff(self):
        from PIL import Image
        qa_render.snippets()
        for name in ("a","b"):
            folder=Path(name)/"scene_artifacts"
            folder.mkdir(parents=True)
            save(folder.parent/"run_environment.json",{"quality_level":1})
            im=Image.new("RGB",(120,100),"blue")
            im.paste("green",(0,0,30,100))
            im.save(folder/"63_0001_LOCAL_0_1_2_WORLD_3_4_5.png")
        self.start(mode="replay",required=["render"],inputs=["a/run_environment.json"],
            qa_render=dict(folder="a",baseline="b",scene=63,total=1,quality=1))
        result=self.execute()
        self.assertTrue(result["ok"],result)
        self.assertTrue((Path(result["attempt"])/"render/diff/1/comparison.png").is_file())
        (Path("a/scene_artifacts")/"broken.png").write_bytes(b"")
        self.assertTrue(runner.status(self.task)["hold"])

    def test_reject_unexpected_red(self):
        folder=self.root/"redgreen"
        folder.mkdir()
        (self.root/"editmode").mkdir()
        save(self.root/"editmode/reading.json",{"status":"REPLAY_OK"})
        Path("green.xml").write_text('<test-run total="1"><test-case fullname="A" result="Passed"/></test-run>')
        Path("red.xml").write_text('<test-run total="1" failed="1" result="Failed"><test-case fullname="A" result="Failed"><failure><message>wrong</message></failure></test-case></test-run>')
        save(Path("receipt"),dict(environment="test",platform="editmode",candidate="old",
                                  xml_sha256=digest("red.xml"),exit_code=2))
        cfg=dict(self.config,nunit=dict(editmode=dict(xml="green.xml",red=dict(
            xml="red.xml",receipt="receipt",failures={"A":"right"}))))
        with self.assertRaisesRegex(ValueError,"wrong failure"):
            executors.pair(cfg,folder)


    @unittest.skipUnless(os.name=="nt" and shutil.which("pwsh"),"Windows wrappers")
    def test_manifest_backup_and_drift(self):
        # Use the installed t3-env.ps1 with a private p4 stub, never the user's P4 client.
        pkg=self.root/"jnunity-packages"/"com.example"
        pkg.mkdir(parents=True)
        target=self.project/"client/Packages/manifest.json"
        save(target,dict(dependencies={"com.example":"1.0"}))
        before=target.read_bytes()
        backup=self.root/"backup"
        (self.root/"p4.cmd").write_text("@echo off\nexit /b 0\n")
        cfg=dict(mode="verify",packages={"com.example":"com.example"})
        def isolated(cmd,limit,work=None):
            if cmd[0]=="p4":
                return 0,"stub opened",""
            self.assertEqual(cmd[0],"pwsh")
            proc=subprocess.run([shutil.which("pwsh"),*map(str,cmd[1:])],cwd=work,
                env=dict(os.environ,PATH=str(self.root)),capture_output=True,text=True,timeout=limit)
            return proc.returncode,proc.stdout,proc.stderr
        with patch.object(executors,"overrides",return_value={"com.example":pkg}),patch.object(executors,"invoke",isolated):
            executors.manifest(cfg,backup)
            applied=target.read_bytes()
            self.assertEqual(json.loads(applied)["dependencies"]["com.example"],"file:"+pkg.as_posix())
            target.write_text("new user edit")
            with self.assertRaisesRegex(ValueError,"backup changed"):
                executors.manifest(cfg,backup,True)
            target.write_bytes(applied)
            executors.manifest(cfg,backup,True)
            self.assertEqual(target.read_bytes(),before)

    def test_prior_scene_result_is_not_new_progress(self):
        prior="finished=false stopped=false SCENE 100 WAYPOINT 70 70 SCENE_RESULT true UI_CLEANUP nil nil nil VH_RUNNING false"
        self.assertTrue(qa_render.pending_scene(prior))
        self.assertFalse(qa_render.pending_scene(prior.replace("VH_RUNNING false","VH_RUNNING true")))
        self.assertFalse(qa_render.pending_scene(prior.replace("finished=false","finished=true")))
        self.assertFalse(qa_render.pending_scene(prior.replace("nil nil nil","19211 1 false")))

    def test_capture_contract(self):
        from PIL import Image
        p=self.project/"client/PersistentData"
        p.mkdir()
        env=dict(quality_level=1,entity_id="123",unity_pid=99,graphics_device_type=21)
        save(Path("environment.json"),env)
        plan={"scene_ids":[63],"waypoint_count":1}
        save(Path("scope.json"),plan)
        opts=dict(scene=63,total=1,quality=1,capture=True,scope="scope.json",environment="environment.json")
        out=self.root/"out"
        out.mkdir()
        def gm(folder,action,*args):
            if action=="server-console":
                return "<Entity[Avatar]:123 1>"
            lua=(out/"request.lua").read_text(encoding="utf8")
            if "VH_READY" in lua:
                self.assertIn("bd.qualityManager:_uiLevelToInternalLevel(1)",lua)
                self.assertIn("GetCurrentInternalLevel()==vhLevel",lua)
                return "VH_READY 21 0"
            if "VH_STOPPED" not in lua:
                self.assertIn("assert(vhLevel==0)",lua)
            if "VH_STARTED" in lua:
                self.assertIn("GetCurrentInternalLevel() ~= vhLevel",lua)
                self.assertNotIn("GetCurrentInternalLevel() ~= captureQuality",lua)
                img=Image.new("RGB",(100,80),"blue")
                img.paste("green",(0,0,30,80))
                img.save(p/"online_63_0001_LOCAL_1_2_3_WORLD_1_2_3.png")
                return "VH_STARTED"
            if "VH_STOPPED" in lua:
                return "VH_STOPPED"
            return "finished=true stopped=false SCENE 100 WAYPOINT 1 1 SCENE_RESULT true UI_CLEANUP 63 1 true"
        with patch.object(qa_render,"gm",side_effect=gm),patch.object(qa_render.time,"sleep"),\
             patch.object(qa_render,"invoke",return_value=(0,json.dumps(plan),"")),\
             patch.object(qa_render.t3_cli,"handshake",return_value={"pid":99}):
            result,_=qa_render.run(dict(self.config,cli={},qa_render=opts),out)
            self.assertEqual(result["ordinary"],1)
            self.assertEqual(json.loads((out/"run_environment.json").read_text())["internal_quality_level"],0)
            save(Path("environment.json"),dict(env,internal_quality_level=1))
            with self.assertRaisesRegex(ValueError,"QA internal quality changed"):
                qa_render.capture(dict(self.config,cli={},qa_render=opts),out)
            self.assertEqual(len(list(p.glob("*.png"))),1)
