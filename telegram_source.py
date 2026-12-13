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

def tg_cmd_help() -> str:
    return (
        "🤖 <b>Commandes bot v7.0.9</b>\n\n"
        "<b>── Lecture ──</b>\n"
        "/status       → Portfolio + positions + perf 24h\n"
        "/positions    → Détail complet positions\n"
        "/config       → Paramètres actifs\n"
        "/perf         → Stats trades du jour\n"
        "/regime       → Sous-régime marché + profil [V708]\n"
        "/weakness     → Faiblesse des positions ouvertes [V708]\n\n"
        "<b>── Actions ──</b>\n"
        "/sync         → Rescan Binance + reset peak\n"
        "/sell PAIR    → Vente immédiate\n"
        "/sell all     → Ferme toutes les positions\n"
        "/sl PAIR PRIX → Modifie le SL\n"
        "/block PAIR   → Bloque rachats paire\n"
        "/unblock PAIR → Débloque\n"
        "/pause 30m|2h → Pause en minutes ou heures\n"
        "/resume       → Reprend après pause\n\n"
        "<b>── Config live ──</b>\n"
        "/set PARAM VAL → Modifie paramètre\n"
        "  Ex: /set GREYLIST_SCORE_MIN_V703 50\n"
        "  Ex: /set BREAKEVEN_TRIGGER_PCT 0.015\n"
        "  Ex: /set COOLDOWN_POST_TRADE_SEC 900\n\n"
        "<b>── Système ──</b>\n"
        "/whitelist [N] → Force refresh whitelist\n"
        "/stop          → Arrêt propre du bot\n"
        "/help          → Cette aide\n\n"
        "<b>── Scoring v7081 + Gate WL v7.0.9 ──</b>\n"
        "Seuil 68/100 + profil régime, puis Gate WL :\n"
        "  Score≥75 | RSI 50-68 | G2≥27 OU Score≥80 | Range&gt;15→Score≥80\n"
        "  Alloc WL 30%(≥80)/15%(75-79) | SL cap WL -2% | Capital WL max 90%\n"
        "  Cooldown même paire 30min | 1 position WL/symbole\n"
        "R1: RSI≥75 | R2: Vol&lt;0.10x | R4: G24h&gt;25% (bloquants)\n"
        "R3 retiré → malus extension progressif (gain 24h)\n"
        "Malus balance G2-G3 ; 7 sous-régimes adaptent la sélectivité"
    )

def tg_cmd_status(client: Client) -> str:
    total_val = get_portfolio_value(client)
    usdt_free = get_balance(client, "USDT")
    update_portfolio_history(total_val)
    perf_24h = get_drawdown_24h(total_val)
    with state["lock"]:
        positions = dict(state["open_positions"])
        gl_positions = dict(state["greylist_positions"])
        pause_until = state["pause_until"]
        blocked = set(state["blocked_pairs"])
        fg_val = state["fear_greed_value"]
        fg_source = state.get("fear_greed_source", "?")
        fg_ts = state.get("fear_greed_timestamp")
        ema_ratio = state.get("ema_cross_ratio", 0.0)

    fg_age = _age_hours(fg_ts) * 60 if fg_ts else None
    lines = [
        f"📊 <b>STATUS — {utc_now().strftime('%H:%M')} UTC</b>",
        f"💼 Portfolio  : <code>{total_val:.2f} USDT</code>",
        f"💵 Libre      : <code>{usdt_free:.2f} USDT</code>",
        f"📈 Perf 24h   : <code>{perf_24h:+.2f}%</code>",
        f"🕐 Session    : <code>{get_session_name()}</code>",
        f"😨 Fear&Greed : <code>{fg_val}/100 [{fg_source}]"
        + (f" — {fg_age:.0f}min</code>" if fg_age is not None else "</code>"),
        f"📡 Marché     : <code>{_market_mode_label(fg_val, ema_ratio)}</code> | EMA↓ {ema_ratio*100:.0f}%",
        f"⭐ Version    : <code>v7.0.9</code>",
        f"📌 Positions : <code>{len(positions)} WL + {len(gl_positions)} GL</code>",
    ]
    if pause_until and utc_now() < _make_aware(pause_until):
        rem = (_make_aware(pause_until) - utc_now()).total_seconds() / 60
        lines.append(f"⏸ Pause : <code>{rem:.0f}min restantes</code>")
    if blocked:
        lines.append(f"🚫 Bloquées : <code>{', '.join(sorted(blocked))}</code>")
    return "\n".join(lines)

def tg_cmd_positions(client: Client) -> str:
    with state["lock"]:
        main_positions = dict(state["open_positions"])
        gl_positions = dict(state["greylist_positions"])
    if not main_positions and not gl_positions:
        return "📭 Aucune position ouverte."

    lines = [
        f"📌 <b>Positions ouvertes ({len(main_positions) + len(gl_positions)})</b>"
    ]
    for label, positions in (("WL", main_positions), ("GL", gl_positions)):
        for pair, pos in positions.items():
            try:
                cur = get_price(client, pair)
                entry = float(pos["entry_price"])
                pct = (cur - entry) / entry * 100
                palier = float(pos.get("highest_palier", 0.0))
                sl = float(pos.get("stop", 0.0))
                sl_pct = (sl - entry) / entry * 100 if entry else 0.0
                age_h = _age_hours(pos.get("entry_time"))
                score_entry = pos.get("score_v703", "?")
                ico = "🟢" if pct >= 0 else "🔴"
                lines.append(
                    f"\n{ico} <b>{pair}</b> [{label}]\n"
                    f"  Entrée : <code>{entry:.6f}</code> → <code>{cur:.6f}</code>\n"
                    f"  PnL    : <code>{pct:+.2f}%</code> | Palier +{palier*100:.0f}%\n"
                    f"  SL     : <code>{sl:.6f}</code> ({sl_pct:+.2f}%)\n"
                    f"  Score entrée : <code>{score_entry}/100</code> | Âge : <code>{age_h:.1f}h</code>"
                )
            except Exception as e:
                lines.append(f"\n⚠️ {pair} [{label}] — erreur: {e}")
    return "\n".join(lines)

def tg_cmd_config() -> str:
    lines = [
        "⚙️ <b>Configuration active — v7.0.9</b>",
        f"  Max positions    : <code>{MAX_OPEN_POS}</code>",
        f"  Alloc WL (v7.0.9): <code>Score≥80 → {WL_ALLOC_HIGH_PCT*100:.0f}% | 75-79 → {WL_ALLOC_LOW_PCT*100:.0f}%</code>",
        f"  Alloc GL/legacy  : <code>{ALLOC_PCT*100:.0f}%</code>",
        f"  Gate WL (v7.0.9): <code>Score≥75 | RSI 50-68 | G2≥27 OU Score≥80 | Range&gt;15→Score≥80</code>",
        f"  SL cap WL        : <code>-{WL_SL_HARD_CAP_PCT*100:.0f}% (stop init WL jamais &lt; -{WL_SL_HARD_CAP_PCT*100:.0f}%)</code>",
        f"  Capital WL max   : <code>{MAX_WL_DEPLOYED_PCT*100:.0f}% déployé</code>",
        f"  Cooldown m. paire: <code>{SAME_PAIR_COOLDOWN_SEC//60}min depuis le dernier BUY</code>",
        f"  Fenêtre creuse   : <code>{WINDOW_LOW_HOUR_UTC}-{WINDOW_LOW_END_UTC}h UTC → max {WINDOW_LOW_MAX_POS} pos</code>",
        f"  Score eff. shadow: <code>actif (non décisionnel)</code>",
        f"  Régime alloc mod : <code>{'ON' if USE_REGIME_ALLOC_MODIFIER else 'OFF (v7.0.9)'}</code>",
        f"  Seuil /100       : <code>{ENTRY_THRESHOLD} (+ profil régime + gate WL)</code>",
        f"  Break-even       : <code>+{BREAKEVEN_TRIGGER_PCT*100:.1f}% → SL +{BREAKEVEN_SL_PCT*100:.1f}%</code>",
        f"  Cooldown léger   : <code>{COOLDOWN_LIGHT_THRESHOLD_PCT}% → {COOLDOWN_LIGHT_SEC//3600}h</code>",
        f"  Cooldown normal  : <code>{COOLDOWN_NORMAL_SEC//3600}h</code>",
        f"  Cooldown post-trade : <code>{COOLDOWN_POST_TRADE_SEC//60}min (max avec SL)</code>",
        f"  Drawdown stop    : <code>{PORTFOLIO_DRAWDOWN_STOP_PCT*100:.0f}% / alerte uniquement</code>",
        f"  F&G              : <code>CoinyBubble → Alternative.me | {FEAR_GREED_CHECK_INTERVAL_SEC}s</code>",
        f"  GL score min     : <code>{GREYLIST_SCORE_MIN_V703}/100</code>",
        f"  R1 RSI bloc      : <code>≥{75} (70-74 = malus 2pts seulement)</code>",
        f"  R2 Vol bloc      : <code>&lt;0.10x</code>",
        f"  R4 G24h bloc     : <code>&gt;25%</code>",
        f"  UTC partout      : <code>utc_now() — timestamps aware</code>",
    ]
    with state["lock"]:
        blocked = set(state["blocked_pairs"])
    if blocked:
        lines.append(f"  Bloquées : <code>{', '.join(blocked)}</code>")
    return "\n".join(lines)

def tg_cmd_perf() -> str:
    try:
        today = utc_now().strftime("%Y-%m-%d")
        trades_today = []
        if os.path.exists(TRADE_FILE):
            with open(TRADE_FILE, newline="", encoding="utf-8") as f:
                for row in csv.reader(f):
                    if len(row) >= 8 and row[0].startswith(today) and row[2] == "SELL" and row[7]:
                        try:
                            trades_today.append((row[1], float(row[7].replace("%", ""))))
                        except ValueError:
                            pass
        if not trades_today:
            return f"📊 Aucun trade clôturé aujourd'hui ({today})."
        wins = [p for _, p in trades_today if p > 0]
        total = sum(p for _, p in trades_today)
        lines = [
            f"📊 <b>Perf du jour — {today}</b>",
            f"  Trades : <code>{len(trades_today)}</code> | "
            f"WR : <code>{len(wins)/len(trades_today)*100:.0f}%</code>",
            f"  Somme rendements trades : <code>{total:+.2f}%</code>",
        ]
        for pair, pnl in trades_today:
            lines.append(f"  {'✅' if pnl > 0 else '🔴'} {pair} <code>{pnl:+.2f}%</code>")
        return "\n".join(lines)
    except Exception as e:
        return f"⚠️ Erreur lecture trades: {e}"

def tg_cmd_sync(client: Client) -> str:
    try:
        sync_manual_sells(client)
        total_val = get_portfolio_value(client)
        with state["lock"]:
            state["portfolio_peak"] = total_val
            state["portfolio_peak_time"] = utc_now()
            state["drawdown_stop_time"] = None
            main_count = len(state["open_positions"])
            gl_count = len(state["greylist_positions"])
        update_portfolio_history(total_val)
        return (
            f"🔄 <b>Sync effectué</b>\n"
            f"💼 Capital réel : <code>{total_val:.2f} USDT</code>\n"
            f"📊 Peak réinitialisé à <code>{total_val:.2f} USDT</code>\n"
            f"📌 Positions actives : <code>{main_count} WL + {gl_count} GL</code>"
        )
    except Exception as e:
        return f"⚠️ Erreur sync: {e}"

def tg_cmd_sell(client: Client, args: str) -> str:
    target = args.strip().upper()
    with state["lock"]:
        main = dict(state["open_positions"])
        grey = dict(state["greylist_positions"])

    if target == "ALL":
        all_pairs = list(dict.fromkeys(list(main) + list(grey)))
        if not all_pairs:
            return "📭 Aucune position à vendre."
        results = []
        for pair in all_pairs:
            pos = main.get(pair) or grey.get(pair)
            ok = execute_sell(
                client,
                pair,
                pos["quantity"],
                "Vente manuelle Telegram (/sell all)",
                is_sl=False,
            )
            results.append(f"{'✅' if ok else '❌'} {pair}")
        return "🔴 <b>Vente ALL</b>\n" + "\n".join(results)

    pair = target if target.endswith("USDT") else target + "USDT"
    pos = main.get(pair) or grey.get(pair)
    if not pos:
        return f"⚠️ {pair} : aucune position ouverte."
    ok = execute_sell(
        client,
        pair,
        pos["quantity"],
        "Vente manuelle Telegram (/sell)",
        is_sl=False,
    )
    return f"{'✅' if ok else '❌'} {pair} vendu"

def tg_cmd_sl(client: Client, args: str) -> str:
    parts = args.strip().split()
    if len(parts) != 2:
        return "⚠️ Usage : /sl PAIRE PRIX  (ex: /sl NEARUSDT 2.50)"
    pair = parts[0].upper()
    if not pair.endswith("USDT"):
        pair += "USDT"
    try:
        new_sl = float(parts[1])
    except ValueError:
        return "⚠️ Prix invalide."
    with state["lock"]:
        if pair not in state["open_positions"]:
            return f"⚠️ {pair} : aucune position ouverte."
        old_sl = state["open_positions"][pair]["stop"]
        state["open_positions"][pair]["stop"] = new_sl
    save_positions()
    return f"✅ <b>SL modifié — {pair}</b>\nAncien : <code>{old_sl:.6f}</code>\nNouveau : <code>{new_sl:.6f}</code>"

def tg_cmd_set(args: str) -> str:
    parts = args.strip().split()
    if len(parts) != 2:
        return "⚠️ Usage : /set PARAMETRE VALEUR"
    param, val_str = parts[0].upper(), parts[1]
    if param not in TG_SETTABLE_PARAMS:
        allowed = "\n".join(f"  • {k}" for k in TG_SETTABLE_PARAMS)
        return f"⚠️ Paramètre inconnu.\nParamètres autorisés :\n{allowed}"
    min_v, max_v, typ = TG_SETTABLE_PARAMS[param]
    try:
        val = typ(val_str)
    except ValueError:
        return f"⚠️ Valeur invalide pour {param} (attendu {typ.__name__})"
    if not (min_v <= val <= max_v):
        return f"⚠️ {param} doit être entre {min_v} et {max_v}."
    globals()[param] = val
    if param == "ENTRY_THRESHOLD":
        scoring_module.ENTRY_THRESHOLD = int(val)
    return f"✅ <b>{param}</b> = <code>{val}</code>\n⚠️ Actif immédiatement — jusqu'au redémarrage"

def tg_cmd_whitelist(client: Client, args: str = "") -> str:
    global WHITELIST_SIZE
    try:
        if args.strip().isdigit():
            new_size = int(args.strip())
            if 10 <= new_size <= 150:
                WHITELIST_SIZE = new_size
            else:
                return "⚠️ Taille invalide — entre 10 et 150"
        new_wl = build_whitelist(client, size=WHITELIST_SIZE)
        if len(new_wl) < max(len(ANCHOR_PAIRS), WHITELIST_SIZE // 2):
            return f"⚠️ Refresh refusé : seulement {len(new_wl)} paires valides."
        _commit_whitelist(new_wl, "MANUAL", utc_now())
        return (
            f"🔍 <b>Whitelist mise à jour</b>\n"
            f"📊 {len(new_wl)} paires\n"
            f"<code>{' | '.join(new_wl[:10])}{'...' if len(new_wl) > 10 else ''}</code>"
        )
    except Exception as e:
        return f"⚠️ Erreur whitelist: {e}"

def tg_cmd_regime() -> str:
    """[V708] Affiche le sous-régime de marché courant et son profil."""
    with state["lock"]:
        sub = state.get("subregime", "NEUTRAL_STABLE")
        prop = state.get("proposed_subregime", sub)
        relax_c = int(state.get("relax_confirmation_count", 0) or 0)
        harden_c = int(state.get("harden_confirmation_count", 0) or 0)
        brd = state.get("breadth_state", "STABLE")
        d1 = state.get("breadth_delta_1", 0.0)
        d2 = state.get("breadth_delta_2", 0.0)
        emad = state.get("ema_down_current")
        positions = dict(state["open_positions"])
    prof = get_regime_profile(sub)
    eff_max = get_effective_max_positions(sub)
    # [V7082] Ligne d'hystérésis : proposé vs actif + compteur de confirmation.
    if prop == sub:
        hyst_line = f"  Hystérésis  : <code>stable</code>"
    elif _regime_severity(prop) < _regime_severity(sub):
        hyst_line = (f"  Hystérésis  : assouplissement <code>{relax_c}/"
                     f"{REGIME_RELAX_CONFIRMATIONS}</code> (actif conservé)")
    else:
        hyst_line = (f"  Hystérésis  : durcissement <code>{harden_c}/"
                     f"{REGIME_HARDEN_CONFIRMATIONS}</code>")
    lines = [
        f"📡 <b>Régime de marché</b>",
        f"  Régime proposé : <code>{prop}</code>",
        f"  Régime ACTIF   : <code>{sub}</code>",
        hyst_line,
        f"  Breadth     : <code>{brd}</code>",
        f"  EMA↓        : <code>{(emad if emad is not None else 0):.0f}%</code>",
        f"  Δ1 (1 macro): <code>{d1:+.0f}</code>",
        f"  Δ2 (2 macros): <code>{d2:+.0f}</code>",
        f"  ── Profil de sélectivité ──",
        f"  Seuil score : <code>{prof['score_min']}</code>",
        f"  G3 minimum  : <code>{prof['g3_min']}</code>",
        f"  MACD max    : <code>{prof['macd_max']} bougies</code>",
        f"  RSI max     : <code>{prof['rsi_max']:.0f}</code>"
        + (f" | min {prof['rsi_min']:.0f}" if prof['rsi_min'] is not None else ""),
        f"  Gain24h max : <code>{prof['gain24h_max']:.0f}%</code>",
        f"  Vol min     : <code>{prof['vol_min']:.2f}x</code>",
        f"  Slots effectifs : <code>{len(positions)}/{eff_max}</code>",
    ]
    return "\n".join(lines)

def tg_cmd_weakness(client: "Client") -> str:
    """[V708] Affiche la faiblesse des positions ouvertes."""
    with state["lock"]:
        positions = dict(state["open_positions"])
    if not positions:
        return "📭 Aucune position ouverte."
    lines = ["⚠️ <b>Faiblesse des positions</b>"]
    for pair, pos in positions.items():
        ws = pos.get("weakness_score", 0)
        causes = pos.get("weakness_causes", []) or []
        bars = pos.get("closed_5m_bars_since_entry", 0)
        mfe = pos.get("max_gain_pct", 0.0)
        entry = float(pos.get("entry_price", 0))
        stop = float(pos.get("stop", 0))
        sl_pct = (stop - entry) / entry * 100 if entry else 0.0
        palier = float(pos.get("highest_palier", 0.0))
        causes_str = ", ".join(causes) if causes else "—"
        lines.append(
            f"\n<b>{pair}</b> weakness <b>{ws}/8</b>"
            + (" 🪜esc" if palier > 0 else "")
            + f"\n  {causes_str}"
            f"\n  Bougies fermées : {bars} | MFE : {mfe:+.2f}%"
            f"\n  SL dynamique : <code>{sl_pct:+.2f}%</code>"
        )
    return "\n".join(lines)
