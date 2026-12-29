param(
    [string]$LanIp = "10.149.172.5",
    [int]$Port = 20010,
    [int]$ApiPort = 18182,
    [string]$ApiToken = "c3-admin",
    [string]$RoomKey = "c3pass"
)
Set-Location "E:\GPT Work\wt-aces-server"
$env:PYTHONPATH = "E:\GPT Work\wt-aces-server"
python "E:\GPT Work\wt-aces-server\tools\Invoke-C3ClientJoinTest.py" --lan-ip $LanIp --port $Port --api-port $ApiPort --api-token $ApiToken --room-key $RoomKey
exit $LASTEXITCODE
