"""Terminal version of the game. It drives the game only through sim.game (commands in,
view and events out), the same way the web page will.

Run from the repo root with:  python -m sim.cli
"""
from sim.game import new_game, apply, view
from sim.scenarios import (OVERTIME_MAX_HOURS, OVERTIME_PAY_MULT, TRAINING_SPEED_GAIN,
                           TRAINING_RATE_RAISE, MAX_POSTPONEMENTS, RUSH_TIME_CUT, RUSH_PAY_MULT,
                           RUSHES_PER_TASK, RISK_RAMP_START_WEEKS)
from sim.engine import SEARCH_CAP_HOURS

STATUS_WORDS = {"done": "done", "late": "late", "risk": "at risk", "ok": "on track",
                "wait": "waiting", "closed": "never finished"}


def print_status(v):
    if v["season_over"]:
        print(f"\n=== Season over after {v['weeks_played']} weeks ===")
    else:
        print(f"\n=== Week {v['week']} of {v['season_weeks']} ===")
    for w in v["weddings"]:
        when = f"week {w['wedding_week']}"
        if w["postponements"]:
            when += f" (planned {w['planned_week']}, postponed {w['postponements']}x)"
        state_word = {"planned": "", "held": " HELD", "failed": " FAILED"}[w["status"]]
        if w["happiness"]:
            state_word += f", happiness {w['happiness']['total']:g} ({w['happiness']['label']})"
        print(f"Wedding {w['id']}{state_word}: {when}, {w['guests']} guests, "
              f"fee ${w['fee']:,.0f}, spent ${w['spent']:,.0f}, "
              f"profit ${w['profit']:,.0f} ({w['profit_share']:.0%})")
        for t in w["tasks"]:
            if t["status"] == "closed":
                status = "never finished"
            elif t["done_week"] is not None:
                status = f"done week {t['done_week']}" + (" (late)" if t["status"] == "late" else "")
            elif t["status"] == "wait":
                status = f"waiting on {', '.join(t['waiting_on'])}"
            else:
                status = f"{t['hours_left']:g}h left" + (" (late)" if t["status"] == "late" else "")
            extra = ""
            if t["has_tiers"]:
                extra = f"  {t['tier'] or 'no tier'}" + (f", ${t['price']:,.0f}" if t["price"] else "")
            elif t["stars"]:
                extra = f"  {t['stars']} stars, ${t['price']:,.0f}"
            elif t["has_options"] and t["done_week"] is None and (
                    t["keep_searching"] or t["extra_search"]):
                extra = f"  searching +{t['extra_search']:g}h" + ("" if t["keep_searching"] else " (stopping)")
            if t["rushed"]:
                extra += f"  rushed ${t['rush_spent']:,.0f}"
            name = t["name"] + (" *" if t["required"] else "")
            print(f"  {t['key']:<6}{name:<27} due wk {t['due_week']:<3}"
                  f"{status:<24} {t['assigned'] or '-':<4}{extra}")
        if w["status"] == "planned":
            covers = [f"{r['risk']} ({r['cover'].lower()}) " + ("bought" if r["bought"] else f"${r['price']:,.0f}")
                      for r in w["risks"]]
            print(f"  Risk management: {'; '.join(covers)}")
            for r in w["readiness"]:
                print(f"  Day readiness: {r['task']} {r['cause']}: {r['odds']:.0%} chance of a problem")
    for s in v["staff"]:
        queue = " > ".join(s["queue"]) or "(empty)"
        flags = " TRAINING" if s["training"] else " OT" if s["overtime"] else ""
        print(f"  {s['name']} (speed {s['speed']:g}, ${s['rate']:g}/h, "
              f"trained {s['trainings']}/{s['max_trainings']}){flags}: {queue}")
    print("  * required: the wedding fails if it isn't finished by the wedding")
    if v["season_over"]:
        t = v["totals"]
        print(f"Season profit: ${t['profit']:,.0f} ({t['profit_share']:.0%} of fees earned)")
        if t["average_happiness"] is not None:
            print(f"Average happiness: {t['average_happiness']:.1f}")


RUSH_LIMIT = "once" if RUSHES_PER_TASK == 1 else f"up to {RUSHES_PER_TASK} times"
HELP = f"""Commands:
  queue <staff> <task>    add a task to the end of someone's queue, e.g. queue Sam A:T1
  unqueue <staff> <task>  take it out of their queue
  move <staff> <task> <n> move a queued task to spot n (1 = worked first)
  search <task> on|off    venue or catering: keep searching past the effort for better options
                          (up to {SEARCH_CAP_HOURS:g} extra hours); switched off, it ends the next week
  overtime <staff> on|off up to {OVERTIME_MAX_HOURS} hours this week, extra hours at {OVERTIME_PAY_MULT:g}x pay (resets weekly)
  train <staff>           send someone to training this week: no work, +{TRAINING_SPEED_GAIN:g} speed, +${TRAINING_RATE_RAISE:g}/h
  untrain <staff>         cancel this week's training
  buy <wedding> <risk>    buy a backup plan, e.g. buy A rain (rain, dj, officiant, vendors); prices rise
                          from {RISK_RAMP_START_WEEKS} weeks before the wedding
  rush <task>             cut {RUSH_TIME_CUT:.0%} of a queued task's hours left; the hours saved cost
                          {RUSH_PAY_MULT:g}x the assigned person's rate, paid now ({RUSH_LIMIT} per task)
  tier <task> <tier>      decor (T7) or music (T8): Budget, Standard or Premium, e.g. tier A:T7 Premium
  next                    play the week
  quit                    stop"""


def parse(line):
    """Turn a typed line into a command dict, 'quit', or None if it isn't one."""
    parts = line.split()
    if not parts:
        return {}
    cmd, args = parts[0].lower(), parts[1:]
    onoff = {"on": True, "off": False}
    if cmd == "quit":
        return "quit"
    if cmd == "next" and not args:
        return {"type": "end_week"}
    if cmd in ("queue", "unqueue") and len(args) == 2:
        return {"type": cmd, "staff": args[0], "task": args[1]}
    if cmd == "move" and len(args) == 3 and args[2].isdigit():
        return {"type": "move", "staff": args[0], "task": args[1], "position": int(args[2]) - 1}
    if cmd == "overtime" and len(args) == 2 and args[1].lower() in onoff:
        return {"type": "overtime", "staff": args[0], "on": onoff[args[1].lower()]}
    if cmd in ("train", "untrain") and len(args) == 1:
        return {"type": cmd, "staff": args[0]}
    if cmd == "buy" and len(args) == 2:
        return {"type": "buy_risk", "wedding": args[0], "risk": args[1]}
    if cmd == "rush" and len(args) == 1:
        return {"type": "rush", "task": args[0]}
    if cmd == "tier" and len(args) == 2:
        return {"type": "set_tier", "task": args[0], "tier": args[1]}
    if cmd == "search" and len(args) == 2 and args[1].lower() in onoff:
        return {"type": "search", "task": args[0], "on": onoff[args[1].lower()]}
    return None


def print_events(events):
    for event in events:
        if event["type"] in ("option_booked", "tier_booked", "fix_result", "problem", "risk_covered",
                             "day_problem"):
            print("   ", event["text"])
        elif event["type"] not in ("week_ended", "options_ready", "tier_needed",
                                   "inquiry_arrived"):   # prompts show these
            print(" *", event["text"])


def handle(state, line, ask=input):
    """Run one typed line. Returns False when the player wants to quit."""
    command = parse(line)
    if command == "quit":
        return False
    if command == {}:
        return True
    if command is None:
        print(HELP)
        return True
    result = apply(state, command)
    if not result["ok"]:
        print(result["error"])
        return True
    if command["type"] in ("buy_risk", "set_tier", "rush"):
        print_events(result["events"])
    if command["type"] == "end_week":
        shown = [e for e in result["events"] if e["type"] != "week_ended"]
        print_events(shown or [{"type": "note", "text": "Nothing finished this week."}])
        answer_pending(state, result, ask)
    return True


def answer_pending(state, result, ask=input):
    """Ask every decision the week left waiting, then show the results cards."""
    events = list(result["events"])
    while result["view"]["pending"]:
        p = result["view"]["pending"][0]
        command = {"choose_option": ask_option, "decide_wedding": ask_wedding,
                   "answer_fix": ask_fix, "set_tier": ask_tier,
                   "answer_inquiry": ask_inquiry}[p["type"]](p, ask)
        result = apply(state, command)
        if not result["ok"]:
            print(result["error"])
            continue
        print_events(result["events"])
        events += result["events"]
    for event in events:
        if event["type"] in ("day_over", "wedding_failed"):
            wedding = next(w for w in result["view"]["weddings"] if w["id"] == event["wedding"])
            print_card(wedding)


def ask_option(p, ask):
    offers = "  ".join(f"{o['number']}) {o['stars']} stars ${o['price']:,.0f}" for o in p["options"])
    print(f"\n{p['task']} {p['name']} for wedding {p['wedding']}: {offers}")
    while True:
        answer = ask("Pick 1 or 2: ").strip()
        if answer in ("1", "2"):
            return {"type": "choose_option", "task": p["task"], "option": int(answer)}
        print("Type 1 or 2.")


def ask_tier(p, ask):
    print(f"\n{p['task']} {p['name']} for wedding {p['wedding']} finished with no tier.")
    for i, t in enumerate(p["tiers"], 1):
        print(f"  {i}) {t['tier']} ${t['price']:,.0f}, {t['look_points']} happiness")
    numbers = [str(i) for i in range(1, len(p["tiers"]) + 1)]
    while True:
        answer = ask(f"Pick 1-{len(numbers)}: ").strip()
        if answer in numbers:
            return {"type": "set_tier", "task": p["task"], "tier": p["tiers"][int(answer) - 1]["tier"]}
        print(f"Type a number from 1 to {len(numbers)}.")


def ask_wedding(p, ask):
    missing = ", ".join(f"{m['task']} {m['name']}" for m in p["missing"])
    print(f"\nWedding {p['wedding']} is this week, but these aren't finished: {missing}.")
    print(f"  p) postpone one week: ${p['postpone_cost']:,.0f}, {p['postpone_happiness']} happiness "
          f"({p['postponements_left']} of {MAX_POSTPONEMENTS} postponements left)")
    print("  g) go ahead: each unfinished task causes a problem on the day, and late or Budget tasks may too")
    while True:
        answer = ask("Postpone or go ahead? [p/g]: ").strip().lower()
        if answer in ("p", "g"):
            return {"type": "decide_wedding", "wedding": p["wedding"],
                    "choice": "postpone" if answer == "p" else "go_ahead"}
        print("Type p or g.")


VERDICT_WORDS = {"fits": "fits", "tight": "TIGHT", "over": "OVER CAPACITY"}


def ask_inquiry(p, ask):
    c = p["capacity"]
    b = c["busiest"]
    print(f"\nNew client inquiry: wedding {p['wedding']} in week {p['wedding_week']} "
          f"({p['weeks_to_go']} weeks away), {p['guests']} guests, "
          f"{'outdoor' if p['outdoor'] else 'indoor'}, fee ${p['fee']:,.0f}.")
    print(f"  Needs {c['hours_low']}-{c['hours_high']} work hours; first task due week {p['first_due_week']}.")
    print(f"  Capacity: {VERDICT_WORDS[c['verdict']]}. Busiest by week {b['week']}: "
          f"{b['current'] + b['added']} of {b['capacity']} team hours "
          f"({b['share']:.0%}; {b['share_without']:.0%} without this wedding).")
    while True:
        answer = ask("Accept or decline? [a/d]: ").strip().lower()
        if answer in ("a", "d"):
            return {"type": "answer_inquiry", "wedding": p["wedding"], "accept": answer == "a"}
        print("Type a or d.")


def ask_fix(p, ask):
    while True:
        answer = ask(f"Pay ${p['fix_cost']:,.0f} to fix it? "
                     f"({p['fix_chance']:.0%} chance it works) [y/n]: ").strip().lower()
        if answer in ("y", "n"):
            return {"type": "answer_fix", "wedding": p["wedding"], "pay": answer == "y"}
        print("Type y or n.")


def print_card(w):
    score = w["happiness"]
    print(f"\n--- Wedding {w['id']} results ---")
    print(f"  Profit     ${w['profit']:,.0f} ({w['profit_share']:.0%} of the fee)")
    print(f"  Happiness  {score['total']:g} ({score['label']})")
    if w["status"] == "failed":
        print("    The wedding failed, so happiness is 0.")
        return
    most = score["max"]
    print(f"    On time        {score['on_time']:g} / {most['on_time']:g}")
    print(f"    Quality        {score['quality']:g} / {most['quality']:g}")
    print(f"    Look and feel  {score['look']:g} / {most['look']:g}")
    print(f"    The day        {score['day']:g} / {most['day']:g}")
    if score["postponed"]:
        print(f"    Postponed      {score['postponed']:g}")


def main():
    state = new_game()
    print(HELP)
    while True:
        status = view(state)
        if status["season_over"]:
            print_status(status)
            break
        print_status(status)
        try:
            line = input("> ")
        except EOFError:
            break
        if not handle(state, line):
            break


if __name__ == "__main__":
    main()
