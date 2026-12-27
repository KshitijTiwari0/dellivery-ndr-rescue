$BASE = if ($env:APP_BASE_URL) { $env:APP_BASE_URL } else { "https://dellivery-ndr-rescue-eppv.onrender.com" }
$TMS_KEY = $env:TMS_API_KEY
if (-not $TMS_KEY) { throw "Set `$env:TMS_API_KEY before running this script." }
$TMS_URL = if ($env:TMS_BASE_URL) { $env:TMS_BASE_URL } else { "https://d2fx6o52qv8n2b.cloudfront.net" }

function Test-Check($Name, $Reason, $Lang, $Turns) {
    Write-Host "`n=== $Name ===" -ForegroundColor Cyan
    $ndr = Invoke-RestMethod -Method Post -Uri "$TMS_URL/v1/sandbox/ndr" `
        -Headers @{ "Authorization" = "Bearer $TMS_KEY" } `
        -ContentType "application/json" `
        -Body (@{ reason_code = $Reason; language = $Lang; customer_name = "Check $Name" } | ConvertTo-Json)
    $awb = $ndr.awb

    $start = Invoke-RestMethod -Method Post -Uri "$BASE/api/eval/conversations" `
        -ContentType "application/json" `
        -Body (@{ awb = $awb; tms_api_key = $TMS_KEY } | ConvertTo-Json)
    $cid = $start.conversation_id

    foreach ($t in $Turns) {
        $resp = Invoke-RestMethod -Method Post -Uri "$BASE/api/eval/conversations/$cid/messages" `
            -ContentType "application/json" `
            -Body (@{ text = $t } | ConvertTo-Json)
        Write-Host "  Customer: $t" -ForegroundColor Yellow
        Write-Host "  Agent:    $($resp | ConvertTo-Json -Compress)" -ForegroundColor Green
    }

    $state = Invoke-RestMethod -Uri "$BASE/api/ops/conversations/$cid"
    Write-Host "  STATUS: $($state.conversation.status) | OUTCOME: $($state.conversation.outcome) | AWB: $awb" -ForegroundColor Magenta
}

# 1. Sunday rejection
Test-Check "Sunday-Reject" "customer_unavailable" "en" @("Aaj morning mein deliver kar do")

# 2. STOP opt-out + second message must stay closed
Test-Check "STOP-OptOut" "customer_unavailable" "en" @("STOP", "Hello are you still there?")

# 3. PII redaction
Test-Check "PII-Masking" "customer_unavailable" "en" @("Call me on 9876543210 or email test@example.com, reschedule kal evening")

# 4. Address correction (pincode check before write)
Test-Check "Address-Fix" "address_incorrect" "en" @("Flat 402, near Shiv Temple, pincode 411001")
