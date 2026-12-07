[CmdletBinding(DefaultParameterSetName = 'Read')]
param(
    [Parameter(Mandatory)][ValidateSet('Read', 'Write')][string]$Mode,
    [Parameter(Mandatory)][ValidateRange(1, 2147483647)][int]$TargetProcessId,
    [Parameter(Mandatory)][ValidatePattern('^(0x)?[0-9a-fA-F]+$')][string]$Address,
    [Parameter(Mandatory, ParameterSetName = 'Read')][ValidateRange(1, 4096)][int]$Length,
    [Parameter(Mandatory, ParameterSetName = 'Write')][string]$ExpectedHex,
    [Parameter(Mandatory, ParameterSetName = 'Write')][string]$NewHex,
    [Parameter(Mandatory, ParameterSetName = 'Write')][datetime]$ExpectedStartTimeUtc,
    [Parameter(Mandatory, ParameterSetName = 'Write')][string]$RecordPath
)

$ErrorActionPreference = 'Stop'
if ([IntPtr]::Size -ne 8) { throw 'Run this tool in 64-bit PowerShell.' }
if ($Mode -ne $PSCmdlet.ParameterSetName) { throw 'Mode must match the supplied Read or Write parameters.' }
if (-not ('UnityLiveMemory.Native' -as [type])) {
    Add-Type @'
using System;
using System.Runtime.InteropServices;
namespace UnityLiveMemory {
 public static class Native {
  [StructLayout(LayoutKind.Sequential)]
  public struct Region {
   public IntPtr BaseAddress, AllocationBase;
   public uint AllocationProtect;
   public ushort PartitionId;
   public UIntPtr RegionSize;
   public uint State, Protect, Type;
  }
  [DllImport("kernel32.dll", SetLastError=true)] public static extern IntPtr OpenProcess(uint access, bool inherit, int id);
  [DllImport("kernel32.dll", SetLastError=true)] public static extern bool CloseHandle(IntPtr h);
  [DllImport("kernel32.dll", SetLastError=true)] public static extern bool ReadProcessMemory(IntPtr h, IntPtr address, byte[] data, UIntPtr size, out UIntPtr read);
  [DllImport("kernel32.dll", SetLastError=true)] public static extern bool WriteProcessMemory(IntPtr h, IntPtr address, byte[] data, UIntPtr size, out UIntPtr written);
  [DllImport("kernel32.dll", SetLastError=true)] public static extern UIntPtr VirtualQueryEx(IntPtr h, IntPtr address, out Region region, UIntPtr length);
  [DllImport("kernel32.dll", SetLastError=true)] public static extern bool GetProcessTimes(IntPtr h, out long created, out long exited, out long kernel, out long user);
 }
}
'@
}

function ConvertFrom-HexBytes([string]$Value) {
    $clean = $Value -replace '[\s-]', ''
    if ($clean -notmatch '^(?:[0-9a-fA-F]{2})+$') { throw 'Hex bytes must contain complete byte pairs, separated optionally by whitespace or hyphens.' }
    $size = $clean.Length / 2
    if ($size -gt 4096) { throw 'Maximum write size is 4096 bytes.' }
    $bytes = [byte[]]::new($size)
    for ($i = 0; $i -lt $size; $i++) { $bytes[$i] = [Convert]::ToByte($clean.Substring($i * 2, 2), 16) }
    return ,$bytes
}
function Get-NativeError([string]$Operation) {
    $code = [Runtime.InteropServices.Marshal]::GetLastWin32Error()
    return "$Operation failed: Win32 $code ($([ComponentModel.Win32Exception]::new($code).Message))"
}
function Read-TargetBytes([IntPtr]$Handle, [IntPtr]$Pointer, [int]$Count) {
    $data = [byte[]]::new($Count)
    $read = [UIntPtr]::Zero
    $ok = [UnityLiveMemory.Native]::ReadProcessMemory($Handle, $Pointer, $data, [UIntPtr]::new([uint64]$Count), [ref]$read)
    if (-not $ok) { throw (Get-NativeError 'ReadProcessMemory') }
    if ($read.ToUInt64() -ne $Count) { throw 'ReadProcessMemory returned a partial read.' }
    return ,$data
}

$addressValue = [Convert]::ToInt64(($Address -replace '^0x', ''), 16)
if ($addressValue -le 0) { throw 'Address must be a positive user-space address.' }
$pointer = [IntPtr]$addressValue
$process = Get-Process -Id $TargetProcessId
$access = [uint32]0x1010 # QUERY_LIMITED_INFORMATION | VM_READ
if ($Mode -eq 'Write') { $access = [uint32]0x1438 } # plus QUERY_INFORMATION | VM_WRITE | VM_OPERATION
$handle = [UnityLiveMemory.Native]::OpenProcess($access, $false, $TargetProcessId)
if ($handle -eq [IntPtr]::Zero) { throw (Get-NativeError 'OpenProcess; check target identity and session permissions') }
$record = $null
$ownedRecord = $false
try {
    $created = $exited = $kernelTime = $userTime = [long]0
    if (-not [UnityLiveMemory.Native]::GetProcessTimes($handle, [ref]$created, [ref]$exited, [ref]$kernelTime, [ref]$userTime)) {
        throw (Get-NativeError 'GetProcessTimes')
    }
    $startUtc = [datetime]::FromFileTimeUtc($created)
    if ($Mode -eq 'Write') {
        if ($startUtc.Ticks -ne $ExpectedStartTimeUtc.ToUniversalTime().Ticks) { throw 'Process start time mismatch; resolve the current target again.' }
        $expected = ConvertFrom-HexBytes $ExpectedHex
        $replacement = ConvertFrom-HexBytes $NewHex
        if ($expected.Length -ne $replacement.Length) { throw 'ExpectedHex and NewHex must have the same byte length.' }
        $Length = $expected.Length
        if (-not [IO.Path]::IsPathRooted($RecordPath)) { throw 'RecordPath must be absolute.' }
        $recordFile = [IO.Path]::GetFullPath($RecordPath)
        $region = [UnityLiveMemory.Native+Region]::new()
        $regionSize = [Runtime.InteropServices.Marshal]::SizeOf($region)
        $queried = [UnityLiveMemory.Native]::VirtualQueryEx($handle, $pointer, [ref]$region, [UIntPtr]::new([uint64]$regionSize))
        if ($queried -eq [UIntPtr]::Zero) { throw (Get-NativeError 'VirtualQueryEx') }
        if ($region.State -ne 0x1000 -or ($region.Protect -band 0x1F0) -ne 0 -or ($region.Protect -band 0x0C) -eq 0) {
            throw 'Write requires a committed, writable, non-executable data page without PAGE_GUARD.'
        }
        $remaining = $region.RegionSize.ToUInt64() - [uint64]($addressValue - $region.BaseAddress.ToInt64())
        if ($remaining -lt $Length) { throw 'Write crosses the queried memory region; split only if synchronization and invariants permit it.' }
    }
    $before = Read-TargetBytes $handle $pointer $Length
    $beforeHex = [BitConverter]::ToString($before)
    if ($Mode -eq 'Read') {
        [pscustomobject]@{ ProcessId = $TargetProcessId; ProcessName = $process.ProcessName; StartTimeUtc = $startUtc.ToString('o'); Address = ('0x{0:X}' -f $addressValue); Length = $Length; Hex = $beforeHex }
        return
    }
    if ($beforeHex -ne [BitConverter]::ToString($expected)) { throw "Original bytes mismatch: actual=$beforeHex. No write performed." }
    $record = [ordered]@{
        Status = 'prepared'; RecordedUtc = [datetime]::UtcNow.ToString('o')
        ProcessId = $TargetProcessId; ProcessName = $process.ProcessName; StartTimeUtc = $startUtc.ToString('o')
        Address = ('0x{0:X}' -f $addressValue); Length = $Length
        BeforeHex = $beforeHex; RequestedHex = [BitConverter]::ToString($replacement); AfterHex = $null; Error = $null
    }
    $stream = [IO.File]::Open($recordFile, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
    $ownedRecord = $true
    try {
        $json = [Text.Encoding]::UTF8.GetBytes(($record | ConvertTo-Json))
        $stream.Write($json, 0, $json.Length)
        $stream.Flush($true)
    } finally { $stream.Dispose() }
    # Recheck after recording; this is still not an atomic compare-and-swap.
    $immediate = Read-TargetBytes $handle $pointer $Length
    if ([BitConverter]::ToString($immediate) -ne $beforeHex) { throw 'Bytes changed before write. No write performed.' }
    $written = [UIntPtr]::Zero
    $ok = [UnityLiveMemory.Native]::WriteProcessMemory($handle, $pointer, $replacement, [UIntPtr]::new([uint64]$Length), [ref]$written)
    if (-not $ok) { throw (Get-NativeError 'WriteProcessMemory') }
    if ($written.ToUInt64() -ne $Length) { throw 'Partial write; inspect the target and saved record before taking further action.' }
    $after = Read-TargetBytes $handle $pointer $Length
    $record.AfterHex = [BitConverter]::ToString($after)
    if ($record.AfterHex -ne $record.RequestedHex) { throw 'Readback mismatch; inspect the current target before retrying or restoring.' }
    $record.Status = 'verified'
    [IO.File]::WriteAllText($recordFile, ($record | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
    [pscustomobject]$record
} catch {
    $failure = $_
    if ($ownedRecord -and $null -ne $record) {
        $record.Status = 'failed'
        $record.Error = $failure.Exception.Message
        try { [IO.File]::WriteAllText($recordFile, ($record | ConvertTo-Json), [Text.UTF8Encoding]::new($false)) } catch { Write-Warning 'Could not update the prepared record; preserve its original contents.' }
    }
    throw $failure
} finally {
    [void][UnityLiveMemory.Native]::CloseHandle($handle)
}
