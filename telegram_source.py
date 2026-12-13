"""Selected original Telegram functions, preserved verbatim.
Dependencies must be supplied by the offline harness. No requests/exchange import.
This module does not run the original bot or connect to a service.
"""
from __future__ import annotations

def send_telegram(message: str, silent: bool = False) -> bool:
    """Retourne True si le message a réellement été envoyé et accepté par
    l'API Telegram, False sinon (token/chat_id manquant, timeout, erreur
    réseau, ou réponse API non-ok). Tout échec est loggé avec le préfixe
    exact [TELEGRAM-FAIL] pour permettre un grep fiable sur les logs serveur
    et corréler avec les ventes/sorties réelles."""
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        log.error("[TELEGRAM-FAIL] Token ou chat_id manquant — message NON envoyé")
        return False
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
            json={
                "chat_id": TELEGRAM_CHAT_ID,
                "text": message,
                "parse_mode": "HTML",
                "disable_notification": silent,
            },
            timeout=5,
        )
        response.raise_for_status()
        payload = response.json()
        if not payload.get("ok", False):
            log.error(f"[TELEGRAM-FAIL] Réponse API non-OK : {payload}")
            return False
        return True
    except Exception as e:
        log.error(
            f"[TELEGRAM-FAIL] Erreur envoi message "
            f"(extrait: {message[:80]!r}...) : {e}"
        )
        return False

def telegram_listener(client: Client) -> None:
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        log.warning("[TG-CMD] Token ou Chat ID manquant — listener désactivé")
        return

    log.info("[TG-CMD] Listener démarré...")
    last_update_id = None

    if not TELEGRAM_PROCESS_BACKLOG:
        try:
            resp = requests.get(
                f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getUpdates",
                params={"timeout": 0, "allowed_updates": ["message"]},
                timeout=10,
            )
            resp.raise_for_status()
            pending = resp.json().get("result", [])
            if pending:
                last_update_id = max(int(u["update_id"]) for u in pending)
                log.info(
                    f"[TG-CMD] {len(pending)} ancienne(s) commande(s) ignorée(s) au démarrage"
                )
        except Exception as e:
            log.warning(f"[TG-CMD] Impossible de purger le backlog: {e}")

    while not state["stopped"]:
        try:
            params = {"timeout": 2, "allowed_updates": ["message"]}
            if last_update_id is not None:
                params["offset"] = last_update_id + 1
            resp = requests.get(
                f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getUpdates",
                params=params,
                timeout=10,
            )
            resp.raise_for_status()
            data = resp.json()
            if not data.get("ok"):
                time.sleep(2)
                continue

            for update in data.get("result", []):
                last_update_id = int(update["update_id"])
                msg = update.get("message", {})
                chat_id = str(msg.get("chat", {}).get("id", ""))
                text = msg.get("text", "").strip()
                if chat_id != str(TELEGRAM_CHAT_ID) or not text.startswith("/"):
                    continue

                parts = text.split(None, 1)
                cmd = parts[0].lower()
                args = parts[1] if len(parts) > 1 else ""
                log.info(f"[TG-CMD] Commande reçue : {text}")
                try:
                    if cmd == "/status": reply = tg_cmd_status(client)
                    elif cmd == "/positions": reply = tg_cmd_positions(client)
                    elif cmd == "/config": reply = tg_cmd_config()
                    elif cmd == "/perf": reply = tg_cmd_perf()
                    elif cmd == "/sync": reply = tg_cmd_sync(client)
                    elif cmd == "/sell": reply = tg_cmd_sell(client, args)
                    elif cmd == "/sl": reply = tg_cmd_sl(client, args)
                    elif cmd == "/block": reply = tg_cmd_block(args) if args else "⚠️ Usage : /block PAIR"
                    elif cmd == "/unblock": reply = tg_cmd_unblock(args) if args else "⚠️ Usage : /unblock PAIR"
                    elif cmd == "/pause": reply = tg_cmd_pause(args) if args else "⚠️ Usage : /pause 2h"
                    elif cmd == "/resume": reply = tg_cmd_resume()
                    elif cmd == "/set": reply = tg_cmd_set(args)
                    elif cmd == "/whitelist": reply = tg_cmd_whitelist(client, args)
                    elif cmd == "/regime": reply = tg_cmd_regime()
                    elif cmd == "/weakness": reply = tg_cmd_weakness(client)
                    elif cmd == "/stop":
                        send_telegram("🛑 Arrêt du bot en cours...")
                        state["stopped"] = True
                        return
                    elif cmd == "/help": reply = tg_cmd_help()
                    else: reply = f"❓ Commande inconnue : {cmd}\nTape /help pour la liste."
                    send_telegram(reply)
                except Exception as e:
                    log.error(f"[TG-CMD] Erreur {cmd}: {e}")
                    send_telegram(f"⚠️ Erreur commande {cmd}: {e}")
        except Exception as e:
            log.warning(f"[TG-CMD] Erreur polling: {e}")
            time.sleep(5)
        time.sleep(2)

def tg_portfolio_report(client: "Client") -> None:
    global _last_portfolio_report
    now = utc_now()
    if (now - _last_portfolio_report).total_seconds() < 3600:
        return
    _last_portfolio_report = now
    try:
        total_val = get_portfolio_value(client)
        usdt_free = get_balance(client, "USDT")
        update_portfolio_history(total_val)
        drawdown_24h = get_drawdown_24h(total_val)
        with state["lock"]:
            positions = dict(state["open_positions"])
            fg_val    = state.get("fear_greed_value", 50)
            ema_ratio = state.get("ema_cross_ratio", 0.0)
        market_mode = _market_mode_label(fg_val, ema_ratio)
        lines = [
            f"📊 <b>Rapport horaire — {now.strftime('%H:%M')} UTC</b>",
            f"💼 Portfolio : <code>{total_val:.2f} USDT</code>",
            f"💵 Libre     : <code>{usdt_free:.2f} USDT</code>",
            f"📉 Perf 24h  : <code>{drawdown_24h:+.2f}%</code>",
            f"🕐 Session   : <code>{get_session_name()}</code>",
            f"📡 Marché    : <code>{market_mode}</code> | F&G {fg_val} | EMA↓ {ema_ratio*100:.0f}%",
        ]
        if positions:
            lines.append(f"\n<b>Positions ouvertes ({len(positions)}) :</b>")
            for pair, pos in positions.items():
                try:
                    cur    = get_price(client, pair)
                    pct    = (cur - pos["entry_price"]) / pos["entry_price"] * 100
                    palier = pos.get("highest_palier", 0.0)
                    et = pos.get("entry_time")
                    if et is not None:
                        if et.tzinfo is None:
                            et = et.replace(tzinfo=timezone.utc)
                        age_h = (now - et).total_seconds() / 3600
                    else:
                        age_h = 0.0
                    ico = "🟢" if pct >= 0 else "🔴"
                    lines.append(f"  {ico} <b>{pair}</b> <code>{pct:+.2f}%</code> | +{palier*100:.0f}% | {age_h:.1f}h")
                except Exception:
                    pass
        else:
            lines.append("\nAucune position ouverte.")
        send_telegram("\n".join(lines), silent=True)
    except Exception as e:
        log.warning(f"[TELEGRAM] Erreur rapport horaire : {e}")

def tg_time_watch_hourly_report() -> None:
    """[TIME-WATCH] Résumé Telegram horaire optionnel (TIME_WATCH_TELEGRAM_HOURLY_ENABLED).
    Purement informatif — throttle horaire identique à tg_portfolio_report.
    N'effectue aucune lecture/écriture de prix, uniquement de l'état déjà
    accumulé en mémoire par update_time_watch_for_position."""
    global _last_time_watch_report
    if not (TIME_WATCH_ENABLED and TIME_WATCH_TELEGRAM_HOURLY_ENABLED):
        return
    now = utc_now()
    if (now - _last_time_watch_report).total_seconds() < 3600:
        return
    _last_time_watch_report = now
    try:
        with state["lock"]:
            watches = list(state["time_watches"].values())
        if not watches:
            return
        n = len(watches)
        n_scalp_hit = sum(1 for w in watches if w.get("scalp_hit"))
        n_over_120_no_scalp = 0
        n_stagnating_120 = 0
        mfe_before_scalp = []
        time_to_scalp = []
        for w in watches:
            entry_time = w.get("entry_time")
            age_min = _age_hours(entry_time) * 60.0 if isinstance(entry_time, datetime) else 0.0
            if (not w.get("scalp_hit")) and age_min > 120:
                n_over_120_no_scalp += 1
            if w.get("stagnating_120m"):
                n_stagnating_120 += 1
            if w.get("scalp_hit"):
                mfe_before_scalp.append(float(w.get("max_mfe_pct") or 0.0))
                if w.get("minutes_to_scalp_1pct") is not None:
                    time_to_scalp.append(float(w["minutes_to_scalp_1pct"]))
        avg_mfe = sum(mfe_before_scalp) / len(mfe_before_scalp) if mfe_before_scalp else None
        avg_time = sum(time_to_scalp) / len(time_to_scalp) if time_to_scalp else None
        send_telegram(
            f"⏱ <b>TIME WATCH</b>\n"
            f"Positions WL suivies : <code>{n}</code>\n"
            f"Scalp +1% déjà atteint : <code>{n_scalp_hit}</code>\n"
            f"Positions &gt;120min sans scalp : <code>{n_over_120_no_scalp}</code>\n"
            f"Stagnation 120m détectée : <code>{n_stagnating_120}</code>\n"
            f"MFE moyen avant scalp : <code>{f'{avg_mfe:+.2f}%' if avg_mfe is not None else 'null'}</code>\n"
            f"Temps moyen vers scalp +1% : <code>{f'{avg_time:.0f} min' if avg_time is not None else 'null'}</code>",
            silent=True,
        )
    except Exception as e:
        log.warning(f"[TIME-WATCH] Erreur rapport horaire : {e}")

def tg_cmd_pause(args: str) -> str:
    raw = args.strip().lower()
    try:
        # [V706-FIX] "30m" = 30 minutes (avant : interprété comme 30 HEURES).
        # "2h" / "0.5h" / "1" = heures.
        if raw.endswith("m") and not raw.endswith("h"):
            minutes = float(raw[:-1].strip())
        else:
            minutes = float(raw.replace("h", "").strip()) * 60.0
        if minutes <= 0:
            return "⚠️ Durée invalide — ex: /pause 2h, /pause 0.5h, /pause 30m"
        until = utc_now() + timedelta(minutes=minutes)
        with state["lock"]:
            state["pause_until"] = until
        dur = f"{minutes/60:.1f}h" if minutes >= 60 else f"{int(minutes)}min"
        return f"⏸ <b>Pause activée</b>\nDurée : <code>{dur}</code>\nFin : <code>{until.strftime('%H:%M')} UTC</code>"
    except Exception:
        return "⚠️ Usage : /pause 2h  ou  /pause 0.5h  ou  /pause 30m"

def tg_cmd_resume() -> str:
    with state["lock"]:
        state["pause_until"]        = None
        state["drawdown_stop_time"] = None
    return "▶️ <b>Reprise du trading</b>\nPause annulée."

def tg_cmd_block(pair_raw: str) -> str:
    pair = pair_raw.strip().upper()
    if not pair.endswith("USDT"):
        pair += "USDT"
    with state["lock"]:
        state["blocked_pairs"].add(pair)
    return f"🚫 <b>{pair} bloqué</b>"

def tg_cmd_unblock(pair_raw: str) -> str:
    pair = pair_raw.strip().upper()
    if not pair.endswith("USDT"):
        pair += "USDT"
    with state["lock"]:
        state["blocked_pairs"].discard(pair)
    return f"✅ <b>{pair} débloqué</b>"
