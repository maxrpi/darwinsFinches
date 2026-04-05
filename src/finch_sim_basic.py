import argparse
import random
import math
import sys
import csv
from copy import deepcopy

# -----------------------------
# Rounding
# -----------------------------
def apply_rounding(value, mode):
    if mode == "floor":
        return math.floor(value)
    elif mode == "ceil":
        return math.ceil(value)
    elif mode == "nearest":
        return round(value)
    elif mode == "none":
        return value
    else:
        raise ValueError(f"Unknown rounding mode: {mode}")

# -----------------------------
# Species Definition
# -----------------------------
def create_species(initial_pop):
    base = {
        "Cactus Finch": {"diet": {"plant","seed","nectar"}, "habitat": {"arid","scrub"}, "predators": {"cats","rats","owls","hawks"}, "incubation": 12},
        "Grey Warbler Finch": {"diet": {"insect"}, "habitat": {"arid"}, "predators": {"cats","rats"}, "incubation": 14},
        "Large Ground Finch": {"diet": {"seed","nut"}, "habitat": {"arid","scrub"}, "predators": {"cats","rats","owls","hawks"}, "incubation": 12},
        "Large Tree Finch": {"diet": {"insect","fruit"}, "habitat": {"forest"}, "predators": {"cats","rats","owls","pigs"}, "incubation": 12},
        "Medium Ground Finch": {"diet": {"seed"}, "habitat": {"arid","scrub"}, "predators": {"cats","rats","owls","hawks","snakes"}, "incubation": 12},
        "Small Tree Finch": {"diet": {"insect","fruit","seed","nectar"}, "habitat": {"forest","scrub"}, "predators": {"cats","rats"}, "incubation": 12},
        "Vampire Finch": {"diet": {"seed","egg","blood"}, "habitat": {"arid","scrub"}, "predators": {"cats","rats","owls"}, "incubation": 12},
        "Vegetarian Finch": {"diet": {"leaf","flower","fruit"}, "habitat": {"evergreen"}, "predators": {"cats","rats"}, "incubation": 12},
        "Woodpecker Finch": {"diet": {"insect","fruit","seed"}, "habitat": {"forest"}, "predators": {"cats","rats"}, "incubation": 14},
    }

    species = {}
    for name, traits in base.items():
        species[name] = {
            **traits,
            "population": initial_pop,
            "mutations": set()
        }
    return species

# -----------------------------
# Events
# -----------------------------
EVENTS = [
    "Everything is Fine","Conservation","Drought","Dry Weather",
    "Fewer Seeds","Floods","Food is Scarce","Incubation Time",
    "Insects Decline","More Flowers","Owls and Hawks Soar",
    "Parasitic Fly","Predators Decline","Rain",
    "Helpful Mutation","Tree Finches Unite","Veggies Split"
]

def apply_event(species, event, rounding):

    # per-species updates
    for s in species.values():
        pop = s["population"]
        if pop <= 0:
            continue

        if event == "Everything is Fine":
            pop *= 1.25

        elif event == "Conservation":
            pop *= 1.5

        elif event == "Drought":
            if s["diet"] & {"plant","seed","nut","leaf","flower","nectar"}:
                pop *= 0.5
            if s["diet"] & {"insect","blood","egg"}:
                pop *= 1.5

        elif event == "Dry Weather":
            if "arid" in s["habitat"]:
                pop *= 2
            elif "forest" in s["habitat"]:
                pop *= 0.5

        elif event == "Fewer Seeds":
            if "insect" in s["diet"]:
                pop *= 2
            elif s["diet"] & {"seed","nut","leaf","flower","nectar"}:
                pop *= 0.5

        elif event == "Floods":
            if s["habitat"] & {"arid","scrub"}:
                pop *= 0.5

        elif event == "Food is Scarce":
            if len(s["diet"]) > 2:
                pop *= 2
            else:
                pop *= 0.5

        elif event == "Incubation Time":
            pop *= 1.5 if s["incubation"] <= 12 else 0.5

        elif event == "Insects Decline":
            pop *= 0.5 if s["diet"] == {"insect"} else 2

        elif event == "More Flowers":
            if s["diet"] & {"flower","fruit","nectar"}:
                pop *= 2

        elif event == "Owls and Hawks Soar":
            if s["predators"] & {"owls","hawks"}:
                pop *= 0.5
            elif s["predators"] <= {"cats","rats"}:
                pop *= 2

        elif event == "Parasitic Fly":
            # handled after loop for name check
            pass

        elif event == "Predators Decline":
            pop *= 0.5 if s["predators"] <= {"cats","rats"} else 2

        elif event == "Rain":
            if "arid" in s["habitat"]:
                pop *= 0.5
            elif "forest" in s["habitat"]:
                pop *= 2

        s["population"] = apply_rounding(pop, rounding)

    # name-dependent event
    if event == "Parasitic Fly":
        for name, s in species.items():
            if name not in ["Cactus Finch","Woodpecker Finch"]:
                s["population"] = apply_rounding(s["population"] * 0.5, rounding)

    # structural events
    if event == "Tree Finches Unite":
        small = species["Small Tree Finch"]["population"]
        transfer = small // 2
        species["Small Tree Finch"]["population"] -= transfer
        species["Large Tree Finch"]["population"] += transfer

    if event == "Veggies Split":
        veg = species["Vegetarian Finch"]["population"]
        new_pop = veg // 2
        species["Vegetarian Finch"]["population"] -= new_pop
        species["Fruit Finch"] = deepcopy(species["Vegetarian Finch"])
        species["Fruit Finch"]["population"] = new_pop

    if event == "Helpful Mutation":
        winner = random.choice(list(species.keys()))
        species[winner]["mutations"].add(random.choice(["diet","habitat","predator"]))


# -----------------------------
# Simulation
# -----------------------------
def run_sim(rounds, rounding, initial_pop):
    species = create_species(initial_pop)
    history = []

    for r in range(rounds):
        event = random.choice(EVENTS)
        apply_event(species, event, rounding)

        snapshot = {
            "round": r + 1,
            "event": event,
            "populations": {k: v["population"] for k, v in species.items()}
        }
        history.append(snapshot)

    return history


# -----------------------------
# Journal Writer
# -----------------------------
def write_journal(history, out):
    all_species = set()
    for h in history:
        all_species.update(h["populations"].keys())
    all_species = sorted(all_species)

    writer = csv.writer(out)
    header = ["round","event"] + all_species
    writer.writerow(header)

    for h in history:
        row = [h["round"], h["event"]]
        for s in all_species:
            row.append(h["populations"].get(s, 0))
        writer.writerow(row)


# -----------------------------
# CLI
# -----------------------------
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--rounding", default="floor")
    parser.add_argument("--initial-pop", type=int, default=10)
    parser.add_argument("--journal", default=None,
                        help="filename or '-' for stdout")

    args = parser.parse_args()

    for i in range(args.runs):
        history = run_sim(args.rounds, args.rounding, args.initial_pop)

        print(f"\nRun {i+1} complete")

        if args.journal:
            if args.journal == "-":
                write_journal(history, sys.stdout)
            else:
                with open(args.journal, "w", newline="") as f:
                    write_journal(history, f)


if __name__ == "__main__":
    main()