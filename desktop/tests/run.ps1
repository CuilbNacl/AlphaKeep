param([string]$Name="trial",[string]$App="installed")
$ErrorActionPreference="Stop"
$root=(Resolve-Path "$PSScriptRoot\..").Path
if($Name -notmatch '^[a-z0-9]+$'){throw 'Invalid test name'}
$dir="$root\build\$Name"
New-Item -ItemType Directory -Path "$dir\input" -Force|Out-Null
New-Item -ItemType File -Path "$dir\test-only" -Force |Out-Null
$runtime=(Get-ChildItem "$root\data" -Filter "runtime-cu128-*" -Directory|Select-Object -First 1).FullName
& "$runtime\python.exe" -IB -c "import sys;from PIL import Image; im=Image.new('RGBA',(320,240));im.paste((18,100,180,255),(25,40,112,139));im.paste((42,38,99,130),(48,60,88,105));im.save(sys.argv[1])" "$dir\input\sample.png"
$p=Start-Process -WindowStyle Hidden -FilePath "$root\build\$App\AlphaKeep.exe" -ArgumentList "--test $dir $runtime $root\data\models" -PassThru
if(!$p.WaitForExit(315000)){throw "Application timeout"}
Get-Content "$dir\result.txt" -Tail 4
if($p.ExitCode -ne 0){throw "App test failed"}
& "$runtime\python.exe" -IB -c "import sys;from pathlib import Path;from PIL import Image,ImageChops;r=Path(sys.argv[1]);a=Image.open(r/'input/sample.png');b=Image.open(r/'output/sample_x2.png');c=Image.open(r/'compressed/sample.webp');assert b.size==(640,480) and b.mode=='RGBA' and c.size==a.size and c.mode=='RGBA';print(b.size,b.mode,b.getchannel('A').getextrema(),c.size,c.mode)" "$dir"
