<#
.SYNOPSIS
    Inspect Windows iPhone prerequisites without pairing, installing software or registering a runner.
.DESCRIPTION
    Returns a hardware inventory only. No serial number, account name, UDID or USB identifier is emitted.
    A connected phone still needs an independently verified automation session and app channel.
#>
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$inventory = [ordered]@{
    checked_utc = [DateTimeOffset]::UtcNow.ToString('o')
    platform = 'ios'
    host_platform = 'windows'
    device = 'iPhone'
    observation = 'prerequisites_only'
    iphone_count = $null
    apple_usb_driver_present = $null
    mobile_device_service = 'unknown'
    automation_verified = $false
    status = 'INVENTORY_UNAVAILABLE'
}
if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) {
    $inventory.host_platform = 'other'
    $inventory.status = 'WINDOWS_REQUIRED'
    $inventory | ConvertTo-Json
    return
}
try {
    $devices = @(Get-CimInstance -ClassName Win32_PnPEntity -Filter 'Present = TRUE' -Property Name, PNPClass, Status)
    $phones = @($devices | Where-Object { $_.Name -match '\biPhone\b' -and $_.PNPClass -eq 'WPD' })
    $appleUsb = @($devices | Where-Object { $_.Name -match 'Apple Mobile Device.*USB|Apple USB' -and $_.Status -eq 'OK' })
    $inventory.iphone_count = $phones.Count
    $inventory.apple_usb_driver_present = $appleUsb.Count -gt 0
    if ($phones.Count -eq 0) {
        $inventory.status = if ($appleUsb.Count) { 'CHECK_DEVICE_TRUST' } else { 'PENDING_IPHONE' }
    } elseif ($phones.Count -gt 1) {
        $inventory.status = 'SELECT_TEST_DEVICE'
    } elseif ($phones[0].Status -ne 'OK') {
        $inventory.status = 'CHECK_DEVICE_STATUS'
    } else {
        $inventory.status = 'DETECTED_AUTOMATION_UNVERIFIED'
    }
} catch {
    $inventory.status = 'INVENTORY_UNAVAILABLE'
}
try {
    $service = @(Get-Service | Where-Object { $_.DisplayName -match '^Apple Mobile Device (Service|Support)$' })
    $inventory.mobile_device_service = if ($service.Count) { [string]$service[0].Status } else { 'not_detected' }
} catch {
    $inventory.mobile_device_service = 'unknown'
}
$inventory | ConvertTo-Json
