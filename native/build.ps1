# Run with PowerShell 7 + Roslyn. No SDK, admin, NuGet or machine-wide runtime changes.
$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$bin=Join-Path $root 'bin'
[IO.Directory]::CreateDirectory($bin) | Out-Null
$fx="$env:SystemRoot\Microsoft.NET\Framework\v4.0.30319"
$refs=[Microsoft.CodeAnalysis.MetadataReference[]]@(
 foreach($n in 'mscorlib','System','System.Core','System.Drawing','System.Windows.Forms','System.Web.Extensions','System.Xml','System.Xml.Linq','Microsoft.CSharp','System.Data','System.Runtime.Serialization','System.Numerics'){
  [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile("$fx\$n.dll")
 }
)
function Build-ProfaceBinary([string]$name,[string[]]$pattern){
 $trees=[Microsoft.CodeAnalysis.SyntaxTree[]]@(
  foreach($f in Get-ChildItem -Path $pattern -File | Sort-Object Name){
   $code=[IO.File]::ReadAllText($f.FullName)
   [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($code,[Microsoft.CodeAnalysis.CSharp.CSharpParseOptions]::Default,$f.Name,[Text.Encoding]::UTF8)
  }
 )
 $opts=[Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new([Microsoft.CodeAnalysis.OutputKind]::ConsoleApplication).WithPlatform([Microsoft.CodeAnalysis.Platform]::X86).WithOptimizationLevel([Microsoft.CodeAnalysis.OptimizationLevel]::Release).WithDeterministic($true)
 $c=[Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create($name,$trees,$refs,$opts)
 $mem=[IO.MemoryStream]::new()
 try{
  $result=$c.Emit($mem)
  if(-not $result.Success){throw (($result.Diagnostics | ForEach-Object {$_.ToString()}) -join [Environment]::NewLine)}
  [IO.File]::WriteAllBytes("$bin\$name.exe",$mem.ToArray())
  Write-Host "$name ($($mem.Length) bytes)"
 }finally{$mem.Dispose()}
}
Build-ProfaceBinary 'GuardWorker' "$root\engine\*.cs"
Copy-Item -LiteralPath "$root\Worker.config" -Destination "$bin\GuardWorker.exe.config" -Force
