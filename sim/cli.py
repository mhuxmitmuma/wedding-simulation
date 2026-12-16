"""Terminal version of the game: show the week, take queue changes, advance.

Run from the repo root with:  python -m sim.cli
"""
from sim.engine import (advance_week, is_ready, find_task, queue_task, unqueue_task,
                        set_overtime, start_training, cancel_training, set_keep_searching,
                        choose_option, format_options, SEARCH_CAP_HOURS, profit, due_week,
                        decide_wedding, find_wedding, unfinished, postpone_cost, can_postpone,
                        answer_fix, happiness, happiness_max, buy_risk, risk_price,
                        risk_purchases, set_tier, run_held_checks)
from sim.scenarios import (build_state, SEASON_WEEKS, TASK_NAMES, MAX_TRAININGS,
                           OVERTIME_MAX_HOURS, OVERTIME_PAY_MULT, TRAINING_SPEED_GAIN,
                           TRAINING_RATE_RAISE, MAX_POSTPONEMENTS, POSTPONE_HAPPINESS,
                           RISKS, BACKUP_VENDORS, TIER_PRICES, LOOK_POINTS)


def print_status(state):
    if state.week > SEASON_WEEKS:
        print("\n=== Season over ===")
    else:
        print(f"\n=== Week {state.week} of {SEASON_WEEKS} ===")
    for wedding in state.weddings:
        amount, share = profit(wedding)
        when = f"week {wedding.wedding_week}"
        if wedding.postponements:
            when += f" (planned {wedding.planned_week}, postponed {wedding.postponements}x)"
        state_word = {"planned": "", "held": " HELD", "failed": " FAILED"}[wedding.status]
        if wedding.status != "planned":
            score = happiness(wedding)
            state_word += f", happiness {score['total']:g} ({score['label']})"
        print(f"Wedding {wedding.id}{state_word}: {when}, {wedding.guests} guests, "
              f"fee ${wedding.fee:,.0f}, spent ${wedding.spent:,.0f}, "
              f"profit ${amount:,.0f} ({share:.0%})")
        for task in wedding.tasks:
            due = due_week(task, wedding)
            if task.closed:
                status = "never finished"
            elif task.done_week is not None:
                status = f"done week {task.done_week}"
                if task.done_week > due:
                    status += " (late)"
            elif is_ready(task, wedding):
                status = f"{task.effort_left:g}h left"
                if state.week > due:
                    status += " (late)"
            else:
                status = f"waiting on {', '.join(task.depends_on)}"
            extra = ""
            if task.has_tiers:
                extra = f"  {task.tier or 'no tier'}" + (f", ${task.price:,.0f}" if task.price else "")
            elif task.stars:
                extra = f"  {task.stars} stars, ${task.price:,.0f}"
            elif task.has_options and task.done_week is None and (
                    task.keep_searching or task.extra_search):
                extra = f"  searching +{task.extra_search:g}h" + ("" if task.keep_searching else " (stopping)")
            who = ", ".join(task.assigned) or "-"
            name = TASK_NAMES[task.id] + (" *" if task.required else "")
            print(f"  {wedding.id}:{task.id:<4}{name:<27} due wk {due:<3}"
                  f"{status:<24} {who:<4}{extra}")
        if wedding.status == "planned":
            covers = []
            for rid in risk_purchases(wedding):
                label = "backup vendor list" if rid == BACKUP_VENDORS else RISKS[rid]["cover"].lower()
                if rid in wedding.risks_bought:
                    covers.append(f"{rid} ({label}) bought")
                else:
                    covers.append(f"{rid} ({label}) ${risk_price(state, wedding, rid):,.0f}")
            print(f"  Cover: {'; '.join(covers)}")
    for name, staff in state.staff.items():
        speed = max(staff.skills.values())
        queue = " > ".join(state.queues.get(name, [])) or "(empty)"
        flags = " TRAINING" if name in state.training else " OT" if name in state.overtime else ""
        print(f"  {name} (speed {speed:g}, ${staff.hourly_rate:g}/h, "
              f"trained {staff.trainings}/{MAX_TRAININGS}){flags}: {queue}")
    print("  * required: the wedding fails if it isn't finished by the wedding")
    if state.week > SEASON_WEEKS:
        total = sum(profit(w)[0] for w in state.weddings)
        fees = sum(w.fee for w in state.weddings)
        print(f"Season profit: ${total:,.0f} ({total / fees:.0%} of fees)")
        scores = [happiness(w)["total"] for w in state.weddings]
        print(f"Average happiness: {sum(scores) / len(scores):.1f}")


HELP = f"""Commands:
  queue <staff> <task>    add a task to the end of someone's queue, e.g. queue Sam A:T1
  unqueue <staff> <task>  take it out of their queue
  search <task> on|off    venue or catering: keep searching past the effort for better options
                          (up to {SEARCH_CAP_HOURS:g} extra hours); switched off, it ends the next week
  overtime <staff> on|off up to {OVERTIME_MAX_HOURS} hours this week, extra hours at {OVERTIME_PAY_MULT:g}x pay (resets weekly)
  train <staff>           send someone to training this week: no work, +{TRAINING_SPEED_GAIN:g} speed, +${TRAINING_RATE_RAISE:g}/h
  untrain <staff>         cancel this week's training
  buy <wedding> <risk>    buy cover, e.g. buy A rain (rain, dj, officiant, vendors); prices rise
                          from 4 weeks before the wedding
  tier <task> <tier>      decor (T7) or music (T8): Budget, Standard or Premium, e.g. tier A:T7 Premium
  next                    play the week
  quit                    stop"""


def handle(state, line):
    """Run one command. Returns False when the player wants to quit."""
    parts = line.split()
    if not parts:
        return True
    cmd = parts[0].lower()
    if cmd == "quit":
        return False
    if cmd == "next":
        for event in advance_week(state) or ["Nothing finished this week."]:
            print(" *", event)
        while (state.pending_choices or state.pending_tiers or state.pending_weddings
               or state.pending_fixes):
            ask_choices(state)
            ask_tiers(state)
            for line in run_held_checks(state):
                print(" *", line)
            ask_weddings(state)
            ask_fixes(state)
        show_new_cards(state)
        return True
    if cmd in ("queue", "unqueue") and len(parts) == 3:
        name, key = parts[1], parts[2].upper()
        if name not in state.staff:
            print(f"No staff member called {name}.")
            return True
        try:
            (queue_task if cmd == "queue" else unqueue_task)(state, name, key)
        except ValueError as err:
            print(err)
        return True
    if cmd == "overtime" and len(parts) == 3 and parts[2].lower() in ("on", "off"):
        try:
            set_overtime(state, parts[1], parts[2].lower() == "on")
        except ValueError as err:
            print(err)
        return True
    if cmd in ("train", "untrain") and len(parts) == 2:
        try:
            if cmd == "train":
                note = start_training(state, parts[1])
                if note:
                    print(note)
            else:
                cancel_training(state, parts[1])
        except ValueError as err:
            print(err)
        return True
    if cmd == "buy" and len(parts) == 3:
        try:
            paid = buy_risk(state, parts[1].upper(), parts[2].lower())
            print(f"Bought for ${paid:,.0f}.")
        except ValueError as err:
            print(err)
        return True
    if cmd == "tier" and len(parts) == 3:
        try:
            set_tier(state, parts[1].upper(), parts[2].capitalize())
        except ValueError as err:
            print(err)
        return True
    if cmd == "search" and len(parts) == 3 and parts[2].lower() in ("on", "off"):
        try:
            set_keep_searching(state, parts[1].upper(), parts[2].lower() == "on")
        except ValueError as err:
            print(err)
        return True
    print(HELP)
    return True


def ask_choices(state, ask=input):
    """Make the player pick an option for every search that just ended."""
    for key in list(state.pending_choices):
        wedding, task = find_task(state, key)
        print(f"\n{key} {TASK_NAMES[task.id]} for wedding {wedding.id}: {format_options(task)}")
        while True:
            answer = ask("Pick 1 or 2: ").strip()
            if answer not in ("1", "2"):
                print("Type 1 or 2.")
                continue
            option = choose_option(state, key, int(answer) - 1)
            print(f"Booked {option.stars} stars for ${option.price:,.0f}.")
            break


def ask_tiers(state, ask=input):
    """Make the player pick a tier for decor or music that finished without one."""
    for key in list(state.pending_tiers):
        wedding, task = find_task(state, key)
        prices = TIER_PRICES[task.id]
        names = list(prices)
        print(f"\n{key} {TASK_NAMES[task.id]} for wedding {wedding.id} finished with no tier.")
        for i, tier in enumerate(names, 1):
            print(f"  {i}) {tier} ${prices[tier]:,.0f}, {LOOK_POINTS[tier]} happiness")
        while True:
            answer = ask(f"Pick 1-{len(names)}: ").strip()
            if answer in [str(i) for i in range(1, len(names) + 1)]:
                for line in set_tier(state, key, names[int(answer) - 1]):
                    print(" *", line)
                break
            print(f"Type a number from 1 to {len(names)}.")


def ask_weddings(state, ask=input):
    """Postpone or go ahead, for every wedding with only optional tasks unfinished."""
    for wedding_id in list(state.pending_weddings):
        wedding = find_wedding(state, wedding_id)
        missing = ", ".join(f"{t.id} {TASK_NAMES[t.id]}" for t in unfinished(wedding, required=False))
        left = MAX_POSTPONEMENTS - wedding.postponements
        print(f"\nWedding {wedding.id} is this week, but these aren't finished: {missing}.")
        print(f"  p) postpone one week: ${postpone_cost(wedding):,.0f}, {POSTPONE_HAPPINESS} happiness "
              f"({left} of {MAX_POSTPONEMENTS} postponements left)")
        print("  g) go ahead: each unfinished task causes a problem on the day")
        while True:
            answer = ask("Postpone or go ahead? [p/g]: ").strip().lower()
            if answer in ("p", "g"):
                for line in decide_wedding(state, wedding.id, postpone=answer == "p"):
                    print(" *", line)
                break
            print("Type p or g.")


def ask_fixes(state, ask=input):
    """Pay to fix, or leave it, for every wedding day paused on a problem."""
    while state.pending_fixes:
        wedding = find_wedding(state, state.pending_fixes[0])
        problem = wedding.day.pending
        while True:
            answer = ask(f"Pay ${problem.fix_cost:,.0f} to fix it? "
                         f"({problem.fix_chance:.0%} chance it works) [y/n]: ").strip().lower()
            if answer in ("y", "n"):
                break
            print("Type y or n.")
        for line in answer_fix(state, wedding.id, pay=answer == "y"):
            print(" *", line)


_cards_shown = set()


def show_new_cards(state):
    """A happiness card for each wedding whose day just ended (or that just failed)."""
    for wedding in state.weddings:
        over = wedding.status == "failed" or (wedding.day and wedding.day.done)
        if not over or wedding.id in _cards_shown:
            continue
        _cards_shown.add(wedding.id)
        print_card(wedding)


def print_card(wedding):
    score = happiness(wedding)
    amount, share = profit(wedding)
    print(f"\n--- Wedding {wedding.id} results ---")
    print(f"  Profit     ${amount:,.0f} ({share:.0%} of the fee)")
    print(f"  Happiness  {score['total']:g} ({score['label']})")
    if wedding.status == "failed":
        print("    The wedding failed, so happiness is 0.")
        return
    most = happiness_max(wedding)
    print(f"    On time        {score['on_time']:g} / {most['on_time']:g}")
    print(f"    Quality        {score['quality']:g} / {most['quality']:g}")
    print(f"    Look and feel  {score['look']:g} / {most['look']:g} ")
    print(f"    The day        {score['day']:g} / {most['day']:g}")
    if score["postponed"]:
        print(f"    Postponed      {score['postponed']:g}")


def main():
    state = build_state()
    print(HELP)
    while state.week <= SEASON_WEEKS:
        print_status(state)
        try:
            line = input("> ")
        except EOFError:
            break
        if not handle(state, line):
            break
    else:
        print_status(state)


if __name__ == "__main__":
    main()
