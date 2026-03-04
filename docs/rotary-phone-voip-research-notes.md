# Rotary Phone VoIP Project - Research Notes

This document captures the detailed technical research conducted while setting up a vintage Western Electric Model 500 rotary phone on VoIP.ms service. It includes equipment decisions, configuration details, troubleshooting discoveries, and alternative approaches considered.

---

## Table of Contents

1. [Equipment Decisions](#equipment-decisions)
2. [Network Architecture](#network-architecture)
3. [Western Electric 500 Wiring](#western-electric-500-wiring)
4. [VoIP.ms Configuration](#voipms-configuration)
5. [Grandstream HT801 Configuration](#grandstream-ht801-configuration)
6. [DialGizmo Pulse-to-Tone Converter](#dialgizmo-pulse-to-tone-converter)
7. [Troubleshooting Discoveries](#troubleshooting-discoveries)
8. [Cost Analysis](#cost-analysis)
9. [Alternative Approaches Considered](#alternative-approaches-considered)

---

## Equipment Decisions

### Final Equipment List

| Item | Model/Source | Cost | Notes |
|------|--------------|------|-------|
| ATA (Analog Telephone Adapter) | Grandstream HT801 | ~$30 | Amazon ASIN: B00DNTZ8AS |
| Pulse-to-Tone Converter | DialGizmo | ~$35 | dialgizmo.com |
| 4-Prong to RJ11 Adapter | Generic | ~$8 | Amazon or eBay |
| VoIP Service | VoIP.ms | $15 initial deposit | Pay-as-you-go model |

### Why Grandstream HT801?

- Widely supported, well-documented
- Works reliably with VoIP.ms
- Affordable (~$30)
- Single FXS port sufficient for one phone line
- HT802 available if two ports needed (~$40)

### HT801 vs HT801V2

The newer **HT801V2** has different default login credentials:
- **HT801 (original)**: Default password is `admin`
- **HT801V2**: Default password is printed on a **sticker on the bottom of the device** (unique per unit)

If login fails with `admin/admin`, check for the sticker. Factory reset (paperclip in reset hole for 7 seconds) restores the sticker password.

---

## Network Architecture

### Physical Topology

```
Internet
    │
    ▼
SURFboard SB6183 (Cable Modem)
    │
    ▼
Firewalla Gold (Router/Firewall)
    │
    ├──► Eero Mesh WiFi (for wireless devices)
    │
    └──► Grandstream HT801 (Ethernet connection)
              │
              ▼ (RJ11)
         DialGizmo
              │
              ▼ (RJ11)
         4-Prong Adapter
              │
              ▼
         Western Electric 500
```

### Signal Flow

```
VoIP.ms Cloud ◄──SIP/RTP──► HT801 ◄──Analog──► DialGizmo ◄──Pulse──► Rotary Phone
                            (converts digital    (converts pulse
                             to analog)           to DTMF tones)
```

### Firewalla Considerations

- **QoS (Quality of Service)**: Optional but recommended. Prioritize the HT801's IP address or UDP ports 5060 (SIP) and 10000-20000 (RTP)
- **DHCP Reservation**: Recommended for consistent HT801 IP address
- **Port Forwarding**: Usually not needed — HT801 handles NAT traversal with Keep-Alive packets
- **Finding HT801 IP**: Use Firewalla's network device list to find the Grandstream device

---

## Western Electric 500 Wiring

### 4-Prong Connector Wires

The Western Electric Model 500 has three wires in its 4-prong connector:

| Wire Color | Function | RJ11 Pin | Notes |
|------------|----------|----------|-------|
| **GREEN** | Tip (voice) | Pin 3 (center-left) | Primary voice line |
| **RED** | Ring (voice) | Pin 4 (center-right) | Primary voice line |
| **YELLOW** | Ringer ground | Pin 3 (same as GREEN) | Required for ringer to work |

### Critical Discovery: Yellow Wire

**The ringer will not work if the yellow wire is left disconnected.**

The yellow wire provides a ground reference for the mechanical ringer. Connect it to the **same terminal as the green wire** (both go to Pin 3/Tip). You can twist the yellow and green wires together before inserting into the screw terminal.

### RJ11 Pin Layout

Looking at the RJ11 jack with the clip facing down:

```
    ┌─────────┐
    │ 1 2 3 4 │   (Pin 1 on left, Pin 4 on right)
    └────┬────┘
         │
      clip
```

- **Pin 3** (center-left): Tip — connect GREEN and YELLOW
- **Pin 4** (center-right): Ring — connect RED

Standard single-line phones only need pins 3 and 4 (the center pair).

---

## VoIP.ms Configuration

### Account Setup

1. Create account at voip.ms
2. Add initial deposit ($15 minimum, never expires, refundable within 90 days)
3. Purchase a DID (phone number) — $0.85/month for local numbers

### Sub-Account Configuration

Navigate to: **Main Menu → Sub Accounts → Create Sub Account**

| Setting | Value | Notes |
|---------|-------|-------|
| Device Type | ATA device, IP Phone or Softphone | Not "Asterisk/PBX" |
| Protocol | SIP | Standard protocol |
| Dialing Mode | NANPA | North American 10-digit format |
| Username | Your choice (e.g., `rotary`) | Becomes `[account]_[username]` |
| Password | Strong, unique password | Save this for HT801 config |

### Codec Selection

When prompted for allowed codecs:

| Codec | Select? | Notes |
|-------|---------|-------|
| **G.711U (μ-law)** | ✓ Yes | Primary — standard North American voice quality |
| **G.729a** | ✓ Optional | Backup — lower bandwidth, slightly lower quality |
| **G.722** | ✗ No | Wideband — unnecessary for analog phone |
| **GSM** | ✗ No | Mobile codec — not needed |

### DID Configuration

Navigate to: **Main Menu → DID Numbers → Manage DIDs**

1. Click Edit on your phone number
2. Set **Routing** to your sub-account
3. Select **DID Point of Presence (POP)** — choose nearest city server (e.g., `denver.voip.ms`)

### E911 Configuration

**Critical for emergency services!**

Navigate to: **DID Numbers → Emergency Services** (not under Account Settings)

1. Find your phone number and click **Enable**
2. Accept terms and conditions
3. Enter your physical address exactly as first responders would need it
4. Click **Validate**
5. Cost: $1.50 setup + $1.50/month

**Important**: Without E911 configured, dialing 911 will result in a busy signal. VoIP.ms has implemented a fallback that routes 911 calls even without E911 configured, but charges **$75 per attempt** if E911 is not enabled.

### Billing Details

- **Outbound calls**: $0.01/minute
- **Inbound calls**: $0.009/minute
- **Billing increment**: 6 seconds (not full-minute billing)
- **DID monthly fee**: $0.85
- **E911 monthly fee**: $1.50
- **Credit**: Never expires, refundable within 90 days

### Test Numbers (Free)

- **4443**: Echo test — hear your voice repeated back
- **4441**: Speaking clock — hear current time

---

## Grandstream HT801 Configuration

### Finding the IP Address

**Important**: The standard method (dial `***` then `02`) does not work with a rotary phone because it requires DTMF tones.

**Use your router's admin page instead:**

1. Log into your router (commonly 192.168.1.1 or 192.168.0.1)
2. Look for connected devices / DHCP clients / network map
3. Find the device named "Grandstream" or with MAC address starting with `00:0B:82`
4. Note the assigned IP address

**Alternative methods:**

- Network scan: `arp -a | grep -i "00:0b:82"` (Mac/Linux)
- Nmap: `nmap -sn 192.168.1.0/24`
- Grandstream GS Search utility (Windows)

### Web Interface Login

- URL: `http://[HT801-IP-ADDRESS]`
- Username: `admin`
- Password: `admin` (original HT801) or **check sticker on device** (HT801V2)

### FXS Port Settings

Navigate to: **FXS Port** tab

| Setting | Value |
|---------|-------|
| Account Active | Yes |
| Primary SIP Server | `[city].voip.ms` (e.g., `denver.voip.ms`) |
| SIP User ID | `[account]_[subaccount]` (e.g., `123456_rotary`) |
| Authenticate ID | Same as SIP User ID |
| Authenticate Password | Your sub-account password |
| SIP Registration | Yes |
| NAT Traversal | Keep-Alive |
| Use Random SIP Port | Yes |
| Use Random RTP Port | Yes |

### Advanced Settings

Navigate to: **Advanced Settings** tab

| Setting | Value |
|---------|-------|
| Admin Password | **Change from default!** |
| STUN Server | `stun.voip.ms` |
| Automatic Reboot | Optional: "Yes, reboot every day at hour" (set to 3-4 AM) |

### Verifying Registration

After saving and rebooting:

1. Return to HT801 web interface
2. Check **Status** page
3. Look for **Registration: Registered**

If registered, pick up the phone — you should hear dial tone.

---

## DialGizmo Pulse-to-Tone Converter

### How It Works

1. Rotary dial generates **pulse signals** (rapid open/close of circuit)
2. DialGizmo intercepts pulses and counts them
3. After dial returns to rest, DialGizmo generates corresponding **DTMF tone**
4. HT801 receives standard DTMF tones

### Power Source

The DialGizmo draws power from the phone line itself — no external power adapter needed.

### User Experience

When dialing with the rotary phone through DialGizmo:

1. Rotate dial and release
2. Hear clicks as dial returns (original pulse sounds)
3. Hear DTMF beep after dial stops (converted tone)
4. **Wait for the DTMF tone before dialing the next digit**

Dialing too fast (before hearing the tone) may cause missed digits.

### Connection Order

```
HT801 Phone Port ──RJ11──► DialGizmo "LINE" port
DialGizmo "PHONE" port ──RJ11──► 4-prong adapter ──► Rotary Phone
```

---

## Troubleshooting Discoveries

### Busy Signal on All Calls

**Symptom**: Every call (including test numbers like 4443) results in a busy signal.

**Cause**: Stale SIP registration. The HT801 thinks it's connected but the session has timed out.

**Key insight**: The Status page may still show "Registered" even when the connection has dropped. Calls won't appear in VoIP.ms CDRs (Call Detail Records) because they never reach the server.

**Solution**: Reboot the HT801
- Web interface → Advanced Settings → Reboot
- Or power cycle the device

**Prevention**: Enable automatic daily reboot at 3-4 AM in Advanced Settings.

### Ringer Not Working

**Symptom**: Can make and receive calls, but phone doesn't ring on incoming calls.

**Cause**: Yellow wire not connected.

**Solution**: Connect yellow wire to same terminal as green wire (both to Pin 3/Tip).

### No Dial Tone

**Check in order:**

1. HT801 Status page — should show "Registered"
2. VoIP.ms sub-account credentials match HT801 configuration
3. Try different POP server (e.g., switch from `denver.voip.ms` to `chicago.voip.ms`)
4. Verify green and red wires properly connected

### One-Way Audio

**Symptom**: Can hear the other party but they can't hear you, or vice versa.

**Cause**: NAT/firewall issues blocking RTP (audio) packets.

**Solutions:**

1. Enable STUN server: `stun.voip.ms`
2. Set NAT Traversal to "Keep-Alive"
3. Enable "Use Random SIP Port" and "Use Random RTP Port"

### HT801 Login Fails

**For HT801V2**: Check sticker on bottom of device for unique default password.

**For previously configured device**: Factory reset
1. Unplug Ethernet cable
2. Insert paperclip into reset hole on back
3. Hold for 7 seconds
4. Release and reconnect

---

## Cost Analysis

### Upfront Costs

| Item | Cost |
|------|------|
| Grandstream HT801 | ~$30 |
| DialGizmo | ~$35 |
| 4-prong to RJ11 adapter | ~$8 |
| VoIP.ms initial deposit | $15 |
| E911 setup fee | $1.50 |
| **Total** | **~$90** |

### Monthly Costs

| Item | Cost |
|------|------|
| DID (phone number) | $0.85 |
| E911 service | $1.50 |
| Usage (~100 minutes) | ~$1.00 |
| **Total** | **~$3-4/month** |

### Comparison with Alternatives

| Option | Upfront | Monthly | Notes |
|--------|---------|---------|-------|
| **VoIP.ms + HT801** | ~$90 | $3-4 | Most flexible, lowest ongoing cost |
| Xfinity Voice | $0 | $15 | Requires gateway rental, replace existing modem |
| Ooma Telo | $70-100 | $6-9 | Easier setup, higher monthly (taxes/fees) |

**VoIP.ms breakeven vs Xfinity Voice**: ~4 months

---

## Alternative Approaches Considered

### Xfinity Voice with Gateway Rental

**Rejected because:**
- Requires replacing SURFboard SB6183 modem with Xfinity gateway
- $15/month gateway rental fee
- Less flexibility than dedicated VoIP service

### Raspberry Pi as VoIP Gateway

**Rejected because:**
- Raspberry Pi has no analog phone interface (FXS port)
- Would still need HT801 or similar ATA
- SwitchPi FXS HAT costs $80-100 vs $30 for HT801
- Added complexity with no benefit

### Ooma Telo

**Considered but not chosen:**
- Easier setup than VoIP.ms
- Higher upfront cost (~$70-100)
- Monthly taxes/fees of $6-9 vs $3-4 for VoIP.ms
- Less configuration flexibility

### Internal Rotatone Installation

OldPhoneWorks offers a "Rotatone" that installs inside the phone:
- Preserves original appearance (no external box)
- Adds * and # dialing capability
- Adds speed dial memory
- Requires technical expertise to install
- More expensive than external converter

**Chose DialGizmo instead** for simplicity and non-invasive installation.

---

## Technical Reference

### VoIP.ms POP Servers

Format: `[city].voip.ms`

Examples:
- `denver.voip.ms`
- `chicago.voip.ms`
- `newyork.voip.ms`
- `losangeles.voip.ms`
- `seattle.voip.ms`

Choose the server geographically closest to you for best latency.

### Grandstream HT801 MAC Address Prefix

All Grandstream devices have MAC addresses starting with `00:0B:82`. Use this to identify the device on your network.

### SIP/RTP Ports

- **SIP signaling**: UDP 5060
- **RTP audio**: UDP 10000-20000

These may be useful for QoS configuration or firewall rules.

### Pulse Dialing Technical Details

- Each digit generates N pulses (where N is the digit, 0 = 10 pulses)
- Pulse rate: approximately 10 pulses per second
- Inter-digit pause: ~700ms minimum
- DialGizmo waits for dial to return to rest position before generating DTMF

---

## Document History

- **Initial setup**: January 2026
- **Final configuration completed**: March 2026
- **Key discoveries**: Yellow wire for ringer, stale SIP registration fix, HT801V2 password location
