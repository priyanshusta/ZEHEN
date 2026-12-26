param([string]$jobs)
# each line of the jobs file: voice|rate|outfile|text   (Windows' OneCore voices: Heera and Ravi speak Indian English)
[void][Windows.Media.SpeechSynthesis.SpeechSynthesizer,Windows.Media,ContentType=WindowsRuntime]
[void][Windows.Storage.Streams.DataReader,Windows.Storage.Streams,ContentType=WindowsRuntime]
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, $type) { $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(-1) | Out-Null; $t.Result }
$s = New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
foreach ($line in Get-Content -Encoding UTF8 $jobs) {
  $v, $rate, $out, $text = $line -split '\|', 4
  $s.Voice = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | Where-Object { $_.DisplayName -like "*$v*" } | Select-Object -First 1
  $s.Options.SpeakingRate = [double]$rate
  $st = Await ($s.SynthesizeTextToStreamAsync($text)) ([Windows.Media.SpeechSynthesis.SpeechSynthesisStream])
  $r = New-Object Windows.Storage.Streams.DataReader($st.GetInputStreamAt(0))
  Await ($r.LoadAsync([uint32]$st.Size)) ([uint32]) | Out-Null
  $b = New-Object byte[] $st.Size; $r.ReadBytes($b); [IO.File]::WriteAllBytes($out, $b)
}
