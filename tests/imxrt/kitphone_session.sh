# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
# The session of tests/imxrt/kitphone.sh (sourced by tests/imxrt/kitsys.sh:
# sh, frame, touch_, bad come from it): the Teensy's image with flick and
# phoned, the emulated modem (tests/phone/modem.py) on its fourth UART,
# driven through the touch model.  tests/imxrt/kitphone_check.py looks at
# the frames, the transcript and the modem's log.
#
# Where things are (portrait; docs/flick-micro.md, section 6e): the Phone
# tile (266, 276), Messages (54, 380); in Phone the tabs Keypad (84, 65) and
# Recent (236, 65), key k of the keypad at x 64 + 96 (k % 3), y 173 + 58
# (k / 3), below it + (64, 420), the green button (160, 420), backspace
# (256, 420); in a call Mute (64, 216), Keys (160, 216), Speaker (256, 216)
# and the red button (160, 420); a call that comes in: Decline (88, 402),
# Answer (232, 402); in Messages New (272, 43), row i at y 92 + 50 i, in a
# conversation back (26, 41), Send (285, 262 with the keyboard up).
modem() { echo "$*" > $B/modem.ctl; }
# the modem's log has a line that matches $1 (waited for, 30 s)
mlog() { local i=0; while ! grep -q -- "$1" $B/modem.log 2>/dev/null; do i=$((i+1)); [ $i -gt 300 ] && { bad "the modem never logged /$1/"; return 1; }; sleep 0.1; done; }
# /phone/call says $1 (asked of the shell until it does, 30 s)
callis() { local i=0; while :; do sh "echo cs-$1-$i; cat /phone/call"; sed 's/\r//g' $B/shell.out | awk -v m="cs-$1-$i" '$0 == m { on = 1; next } on && /^mark-/ { exit } on' | grep -q "^state $1\$" && return 0; i=$((i+1)); [ $i -gt 60 ] && { bad "/phone/call never said $1"; return 1; }; sleep 0.3; done; }
pkey() { local k; case $1 in '*') k=9 ;; 0) k=10 ;; '#') k=11 ;; *) k=$(($1 - 1)) ;; esac; touch_ tap $((64 + (k % 3) * 96)) $((173 + (k / 3) * 58)); }
# the on-screen keyboard's letters and blanks (its rows at y 341 379 417, the space bar at 455)
L0='qwertyuiopasdfghjklzxcvbnm'
ktype() {
    local t="$1" i c pre s
    for ((i = 0; i < ${#t}; i++)); do
        c="${t:i:1}"
        if [ "$c" = ' ' ]; then touch_ tap 134 455; continue; fi
        pre="${L0%%"$c"*}"; s=${#pre}
        if [ $s -lt 10 ]; then touch_ tap $((s * 32 + 16)) 341
        elif [ $s -lt 19 ]; then touch_ tap $((32 + (s - 10) * 32)) 379
        else touch_ tap $((64 + (s - 19) * 32)) 417; fi
    done
}

sh 'phoned -p 3000 &'
sh 'mkdir /phone; sleep 3; mount /srv/phone /phone; echo kp-status; cat /phone/status'
sh 'flick -d 0 -o 0 &'
sh 'sleep 2'
frame kp-home
# ---- the Phone app: a number dialled on the keypad
touch_ tap 266 276
sh 'sleep 1.5'
frame kp-phone
for d in 5 5 5 0 1 2 3; do pkey $d; done
frame kp-number
touch_ tap 256 420                      # backspace
pkey 9
frame kp-number2
touch_ tap 160 420                      # the green button
mlog '^dial 5550129$'
callis dialing
frame kp-dialing
modem remote alerting
callis alerting
sh 'sleep 1'
frame kp-alerting
modem remote answer
callis active
sh 'sleep 1'
frame kp-active
touch_ tap 64 216                       # Mute
mlog '^mute 1$'
touch_ tap 256 216                      # Speaker
sh 'sleep 1; echo kp-call; cat /phone/call'
frame kp-muted
touch_ tap 160 216                      # Keys
frame kp-keys
pkey 5
pkey '#'
mlog '^dtmf #$'
touch_ tap 64 420                       # Hide keys
sh 'sleep 2'
touch_ tap 160 420                      # the red button
mlog '^hangup$'
callis idle
sh 'sleep 1'
frame kp-ended
touch_ tap 236 65                       # Recent
sh 'sleep 1'
frame kp-recent
touch_ tap 160 115                      # the call: its number on the keypad
frame kp-redial
# ---- a call comes in while another app is on the screen
touch_ swipe 160 478 160 200 8 20       # home
touch_ tap 266 68                       # Clock
sh 'sleep 1'
sh 'echo capture on > /dev/model/audio'
modem ring +15557654321
callis ringing
sh 'sleep 2.5; echo kp-ringctl; cat /dev/audioctl'
frame kp-ring
touch_ swipe 160 478 160 200 8 20       # no gesture leaves it
touch_ tap 160 240                      # nor a tap beside the buttons
frame kp-ring2
touch_ tap 232 402                      # Answer
mlog '^answer$'
callis active
sh 'sleep 1.5; echo capture off > /dev/model/audio'
frame kp-answered
modem remote hangup
callis idle
sh 'sleep 1'
frame kp-hungup
modem ring +15550003333
callis ringing
sh 'sleep 1'
touch_ tap 88 402                       # Decline
callis idle
sh 'sleep 1; echo kp-log; cat /phone/log'
frame kp-declined
# ---- a message arrives: a notification with the chime, and Messages
touch_ swipe 160 478 160 200 8 20       # home
modem 'sms +15551112222 Hello from the network'
sh 'sleep 4; echo kp-smslog; cat /phone/sms/log'
frame kp-bell
touch_ swipe 2 240 200 240 8 20         # the notifications
frame kp-notif
touch_ swipe 318 240 120 240 8 20       # back
touch_ tap 54 380                       # Messages
sh 'sleep 1.5'
frame kp-msgs
touch_ tap 160 92                       # the conversation
sh 'sleep 1.5; echo kp-seen; cat /phone/sms/log'
frame kp-thread
ktype 'on my way'
frame kp-typed
touch_ tap 285 262                      # Send
mlog '^sent +15551112222 on my way$'
sh 'sleep 2.5; echo kp-sent; cat /phone/sms/log'
frame kp-sent
touch_ tap 26 41                        # back to the conversations
sh 'sleep 1'
frame kp-msgs2
touch_ tap 272 43                       # New
sh 'sleep 1'
frame kp-new
# ---- the line: the Teensy's LPUART driver on the model (drivers/tty/lpuart_eia.ad)
sh 'echo kp-line; cat /dev/eia2ctl; cat /dev/model/eia'
sh 'echo reset > /dev/eia2ctl'          # the modem's reset line, pulsed: it restarts, phoned sets it up again
mlog '^line reset$'
sh 'sleep 8; echo kp-reset; cat /phone/status; cat /dev/model/eia; cat /dev/eia2ctl'
sh 'echo flow on > /dev/eia2ctl; echo dtr off > /dev/eia2ctl; echo kp-flow; cat /dev/eia2ctl; phone; echo dtr on > /dev/eia2ctl; echo flow off > /dev/eia2ctl'
mlog '^line dtr 1$'
# ---- what it costs
sh 'echo kp-blocks; cat /proc/blocks; echo kp-ps; ps; echo kp-mem; cat /proc/meminfo'
sh 'echo kp-end'
