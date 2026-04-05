
#!/usr/bin/env python3
"""
finch_tuner.py

Batch simulation and tuning engine for the Darwin's Finches classroom game.

Features
--------
- JSON config-driven parameters
- Batch runs for tuning / balancing
- Per-game summary CSV
- Optional per-round long-format journal CSV
- Aggregate metrics JSON
- Deterministic seeding
- Configurable rounding policy
- Deck draw with or without replacement

Notes
-----
A few source-rule details are ambiguous. This engine makes those choices explicit
in the config so they can be tuned rather than hard-coded.
"""

from __future__ import annotations

import argparse
import copy
import csv
import json
import math
import random
import statistics
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Defaults
# ---------------------------------------------------------------------------

BASE_SPECIES: Dict[str, Dict[str, Any]] = {
    "Cactus Finch": {
        "diet": ["plant", "seed", "nectar"],
        "habitat": ["arid", "scrub"],
        "predators": ["cats", "rats", "owls", "hawks"],
        "incubation": 12,
        "tags": [],
    },
    "Grey Warbler Finch": {
        "diet": ["insect"],
        "habitat": ["arid"],
        "predators": ["cats", "rats"],
        "incubation": 14,  # document says 12-15; defaulted to 14 as midpoint
        "tags": [],
    },
    "Large Ground Finch": {
        "diet": ["seed", "nut"],
        "habitat": ["arid", "scrub"],
        "predators": ["cats", "rats", "owls", "hawks"],
        "incubation": 12,  # document says 10-14; defaulted to 12 as midpoint
        "tags": ["ground"],
    },
    "Large Tree Finch": {
        "diet": ["insect", "fruit"],
        "habitat": ["forest"],
        "predators": ["cats", "rats", "owls", "pigs"],
        "incubation": 12,
        "tags": ["tree"],
    },
    "Medium Ground Finch": {
        "diet": ["seed"],
        "habitat": ["arid", "scrub"],
        "predators": ["cats", "rats", "owls", "hawks", "snakes"],
        "incubation": 12,
        "tags": ["ground"],
    },
    "Small Tree Finch": {
        "diet": ["insect", "fruit", "seed", "nectar"],
        "habitat": ["forest", "scrub"],
        "predators": ["cats", "rats"],
        "incubation": 12,
        "tags": ["tree"],
    },
    "Vampire Finch": {
        "diet": ["seed", "egg", "blood"],
        "habitat": ["arid", "scrub"],
        "predators": ["cats", "rats", "owls"],
        "incubation": 12,
        "tags": [],
    },
    "Vegetarian Finch": {
        "diet": ["leaf", "flower", "fruit"],
        "habitat": ["evergreen"],
        "predators": ["cats", "rats"],
        "incubation": 12,
        "tags": [],
    },
    "Woodpecker Finch": {
        "diet": ["insect", "fruit", "seed"],
        "habitat": ["forest"],
        "predators": ["cats", "rats"],
        "incubation": 14,
        "tags": [],
    },
}

DEFAULT_CONFIG: Dict[str, Any] = {
    "rounds": 10,
    "initial_population": 10,
    "rounding": "floor",
    "draw_mode": "deck",  # deck or replacement
    "allow_repeated_special_events": True,
    "extinction_threshold": 0,
    "species": BASE_SPECIES,
    "event_counts": {
        "Everything is Fine": 2,
        "Conservation": 1,
        "Drought": 1,
        "Dry Weather": 1,
        "Fewer Seeds": 1,
        "Floods": 1,
        "Food is Scarce": 1,
        "Helpful Mutation": 1,
        "Incubation Time": 1,
        "Insects Decline": 1,
        "More Flowers": 1,
        "Ocean Levels Rise": 0,
        "Owls and Hawks Soar": 1,
        "Parasitic Fly": 1,
        "Predators Decline": 1,
        "Rain, Rain Go Away": 1,
        "Tree Finches Unite": 0,
        "Veggies Split": 0,
    },
    "effects": {
        "Everything is Fine": {"growth": 1.25},
        "Conservation": {"growth": 1.50},
        "Drought": {
            "loss_foods": ["plant", "seed", "nut", "leaf", "flower", "nectar"],
            "gain_foods": ["insect", "blood", "egg"],
            "loss_multiplier": 0.50,
            "gain_multiplier": 1.50,
            "stack_multipliers": True,
        },
        "Dry Weather": {
            "gain_habitats": ["arid"],
            "neutral_habitats": ["evergreen", "scrub"],
            "loss_habitats": ["forest"],
            "gain_multiplier": 2.0,
            "loss_multiplier": 0.50,
        },
        "Fewer Seeds": {
            "insect_gain_multiplier": 2.0,
            "decline_foods": ["seed", "nut", "leaf", "flower", "nectar"],
            "decline_multiplier": 0.50,
            "insect_species_rule": "any",  # any or only
        },
        "Floods": {"ground_loss_multiplier": 0.50, "use_ground_tag": True},
        "Food is Scarce": {
            "favored_species": [
                "Vampire Finch",
                "Woodpecker Finch",
                "Small Tree Finch",
                "Cactus Finch",
                "Vegetarian Finch",
            ],
            "favored_multiplier": 2.0,
            "other_multiplier": 0.50,
            "mode": "list",  # list or diet_breadth
            "diet_breadth_threshold": 3,
        },
        "Helpful Mutation": {
            "num_winners": 1,
            "tie_break": "reroll",
            "mutation_types": [
                "predator_protection",
                "broader_diet",
                "broader_habitat",
            ],
            "persistence": "permanent",
            "diet_additions": ["fruit"],
            "habitat_additions": ["scrub"],
            "protect_predators": ["owls", "hawks"],
        },
        "Incubation Time": {
            "threshold_days": 12,
            "short_multiplier": 1.50,
            "long_multiplier": 0.50,
        },
        "Insects Decline": {
            "insect_only_multiplier": 0.50,
            "other_multiplier": 2.0,
        },
        "More Flowers": {
            "foods": ["flower", "fruit", "nectar"],
            "multiplier": 2.0,
        },
        "Ocean Levels Rise": {
            "mode": "metadata_only",  # metadata_only, split_counts_evenly
            "ground_population_factor": 2,  # used only if mode=split_counts_evenly
        },
        "Owls and Hawks Soar": {
            "predators": ["owls", "hawks"],
            "prey_loss_multiplier": 0.50,
            "cats_rats_only_multiplier": 2.0,
        },
        "Parasitic Fly": {
            "protected_species": ["Cactus Finch", "Woodpecker Finch"],
            "multiplier": 0.50,
        },
        "Predators Decline": {
            "cats_rats_only_multiplier": 0.50,
            "other_multiplier": 2.0,
        },
        "Rain, Rain Go Away": {
            "loss_habitats": ["arid"],
            "neutral_habitats": ["evergreen", "scrub"],
            "gain_habitats": ["forest"],
            "loss_multiplier": 0.50,
            "gain_multiplier": 2.0,
        },
        "Tree Finches Unite": {
            "source_species": "Small Tree Finch",
            "target_species": "Large Tree Finch",
            "transfer_fraction": 0.50,
        },
        "Veggies Split": {
            "source_species": "Vegetarian Finch",
            "new_species_name": "Fruit Finch",
            "transfer_fraction": 0.50,
            "new_species_overrides": {
                "diet": ["fruit"],
                "habitat": ["evergreen"],
                "predators": ["cats", "rats"],
                "incubation": 12,
                "tags": [],
            },
        },
    },
}


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------

def deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def apply_rounding(value: float, mode: str) -> float | int:
    if mode == "floor":
        return math.floor(value)
    if mode == "ceil":
        return math.ceil(value)
    if mode == "nearest":
        return int(round(value))
    if mode == "none":
        return float(value)
    raise ValueError(f"Unknown rounding mode: {mode}")


def entropy_from_counts(values: Iterable[float]) -> float:
    vals = [float(v) for v in values if v > 0]
    total = sum(vals)
    if total <= 0:
        return 0.0
    ent = 0.0
    for v in vals:
        p = v / total
        ent -= p * math.log(p, 2)
    return ent


def gini_from_counts(values: Iterable[float]) -> float:
    vals = sorted(float(v) for v in values if v >= 0)
    n = len(vals)
    if n == 0:
        return 0.0
    total = sum(vals)
    if total == 0:
        return 0.0
    weighted = 0.0
    for i, x in enumerate(vals, start=1):
        weighted += i * x
    return (2 * weighted) / (n * total) - (n + 1) / n


def make_species_state(species_cfg: Dict[str, Dict[str, Any]], initial_population: float) -> Dict[str, Dict[str, Any]]:
    species = {}
    for name, traits in species_cfg.items():
        species[name] = {
            "name": name,
            "population": initial_population,
            "diet": list(traits["diet"]),
            "habitat": list(traits["habitat"]),
            "predators": list(traits["predators"]),
            "incubation": traits["incubation"],
            "tags": list(traits.get("tags", [])),
            "mutations": [],
            "metadata": {},
        }
    return species


# ---------------------------------------------------------------------------
# Event engine
# ---------------------------------------------------------------------------

def modify_population(species: Dict[str, Any], multiplier: float, rounding: str) -> None:
    species["population"] = apply_rounding(float(species["population"]) * multiplier, rounding)


def extinct(species: Dict[str, Any], threshold: float) -> bool:
    return species["population"] <= threshold


def event_everything_is_fine(state, cfg, rounding):
    mult = cfg["effects"]["Everything is Fine"]["growth"]
    for sp in state.values():
        modify_population(sp, mult, rounding)


def event_conservation(state, cfg, rounding):
    mult = cfg["effects"]["Conservation"]["growth"]
    for sp in state.values():
        modify_population(sp, mult, rounding)


def event_drought(state, cfg, rounding):
    ecfg = cfg["effects"]["Drought"]
    loss_foods = set(ecfg["loss_foods"])
    gain_foods = set(ecfg["gain_foods"])
    for sp in state.values():
        mult = 1.0
        diets = set(sp["diet"])
        if diets & loss_foods:
            mult *= ecfg["loss_multiplier"]
        if diets & gain_foods:
            mult *= ecfg["gain_multiplier"]
        modify_population(sp, mult, rounding)


def event_dry_weather(state, cfg, rounding):
    ecfg = cfg["effects"]["Dry Weather"]
    gain_h = set(ecfg["gain_habitats"])
    loss_h = set(ecfg["loss_habitats"])
    for sp in state.values():
        habitats = set(sp["habitat"])
        mult = 1.0
        if habitats & gain_h:
            mult = ecfg["gain_multiplier"]
        elif habitats & loss_h:
            mult = ecfg["loss_multiplier"]
        modify_population(sp, mult, rounding)


def event_fewer_seeds(state, cfg, rounding):
    ecfg = cfg["effects"]["Fewer Seeds"]
    decline_foods = set(ecfg["decline_foods"])
    for sp in state.values():
        diets = set(sp["diet"])
        if (ecfg.get("insect_species_rule", "any") == "any" and "insect" in diets) or (
            ecfg.get("insect_species_rule", "any") == "only" and diets == {"insect"}
        ):
            modify_population(sp, ecfg["insect_gain_multiplier"], rounding)
        elif diets & decline_foods:
            modify_population(sp, ecfg["decline_multiplier"], rounding)


def event_floods(state, cfg, rounding):
    ecfg = cfg["effects"]["Floods"]
    for sp in state.values():
        is_ground = ("ground" in sp.get("tags", [])) if ecfg.get("use_ground_tag", True) else False
        if is_ground:
            modify_population(sp, ecfg["ground_loss_multiplier"], rounding)


def event_food_is_scarce(state, cfg, rounding):
    ecfg = cfg["effects"]["Food is Scarce"]
    mode = ecfg.get("mode", "list")
    favored_names = set(ecfg.get("favored_species", []))
    breadth_threshold = int(ecfg.get("diet_breadth_threshold", 3))
    for name, sp in state.items():
        favored = False
        if mode == "list":
            favored = name in favored_names
        elif mode == "diet_breadth":
            favored = len(set(sp["diet"])) >= breadth_threshold
        if favored:
            modify_population(sp, ecfg["favored_multiplier"], rounding)
        else:
            modify_population(sp, ecfg["other_multiplier"], rounding)


def event_helpful_mutation(state, cfg, rounding, rng):
    ecfg = cfg["effects"]["Helpful Mutation"]
    candidates = list(state.keys())
    if not candidates:
        return
    num_winners = min(int(ecfg.get("num_winners", 1)), len(candidates))
    rolls = {name: rng.randint(1, 6) for name in candidates}
    winners = []

    while len(winners) < num_winners:
        max_roll = max(rolls[n] for n in candidates if n not in winners)
        tied = [n for n in candidates if n not in winners and rolls[n] == max_roll]
        if len(tied) == 1:
            winners.append(tied[0])
        else:
            if ecfg.get("tie_break", "reroll") == "reroll":
                rerolls = {n: rng.randint(1, 6) for n in tied}
                best = max(rerolls.values())
                tied2 = [n for n, r in rerolls.items() if r == best]
                if len(tied2) == 1:
                    winners.append(tied2[0])
                else:
                    winners.append(rng.choice(tied2))
            else:
                winners.append(rng.choice(tied))

    for winner in winners:
        mutation = rng.choice(list(ecfg["mutation_types"]))
        state[winner]["mutations"].append(mutation)
        if mutation == "predator_protection":
            protected = set(ecfg.get("protect_predators", []))
            state[winner]["metadata"].setdefault("protected_predators", set()).update(protected)
        elif mutation == "broader_diet":
            additions = ecfg.get("diet_additions", [])
            for food in additions:
                if food not in state[winner]["diet"]:
                    state[winner]["diet"].append(food)
        elif mutation == "broader_habitat":
            additions = ecfg.get("habitat_additions", [])
            for hab in additions:
                if hab not in state[winner]["habitat"]:
                    state[winner]["habitat"].append(hab)


def event_incubation_time(state, cfg, rounding):
    ecfg = cfg["effects"]["Incubation Time"]
    threshold_days = ecfg["threshold_days"]
    for sp in state.values():
        if sp["incubation"] > threshold_days:
            modify_population(sp, ecfg["long_multiplier"], rounding)
        else:
            modify_population(sp, ecfg["short_multiplier"], rounding)


def event_insects_decline(state, cfg, rounding):
    ecfg = cfg["effects"]["Insects Decline"]
    for sp in state.values():
        if set(sp["diet"]) == {"insect"}:
            modify_population(sp, ecfg["insect_only_multiplier"], rounding)
        else:
            modify_population(sp, ecfg["other_multiplier"], rounding)


def event_more_flowers(state, cfg, rounding):
    ecfg = cfg["effects"]["More Flowers"]
    foods = set(ecfg["foods"])
    for sp in state.values():
        if set(sp["diet"]) & foods:
            modify_population(sp, ecfg["multiplier"], rounding)


def event_ocean_levels_rise(state, cfg, rounding):
    ecfg = cfg["effects"]["Ocean Levels Rise"]
    mode = ecfg.get("mode", "metadata_only")
    if mode == "metadata_only":
        for sp in state.values():
            if "ground" in sp.get("tags", []):
                sp["metadata"]["subpopulations"] = 4
    elif mode == "split_counts_evenly":
        factor = float(ecfg.get("ground_population_factor", 2))
        for sp in state.values():
            if "ground" in sp.get("tags", []):
                modify_population(sp, factor, rounding)
                sp["metadata"]["subpopulations"] = 4


def event_owls_and_hawks_soar(state, cfg, rounding):
    ecfg = cfg["effects"]["Owls and Hawks Soar"]
    target_preds = set(ecfg["predators"])
    for sp in state.values():
        predators = set(sp["predators"])
        protected = set(sp["metadata"].get("protected_predators", set()))
        effective_predators = predators - protected
        if effective_predators & target_preds:
            modify_population(sp, ecfg["prey_loss_multiplier"], rounding)
        elif effective_predators <= {"cats", "rats"}:
            modify_population(sp, ecfg["cats_rats_only_multiplier"], rounding)


def event_parasitic_fly(state, cfg, rounding):
    ecfg = cfg["effects"]["Parasitic Fly"]
    protected = set(ecfg["protected_species"])
    for name, sp in state.items():
        if name not in protected:
            modify_population(sp, ecfg["multiplier"], rounding)


def event_predators_decline(state, cfg, rounding):
    ecfg = cfg["effects"]["Predators Decline"]
    for sp in state.values():
        preds = set(sp["predators"])
        protected = set(sp["metadata"].get("protected_predators", set()))
        effective_predators = preds - protected
        if effective_predators <= {"cats", "rats"}:
            modify_population(sp, ecfg["cats_rats_only_multiplier"], rounding)
        else:
            modify_population(sp, ecfg["other_multiplier"], rounding)


def event_rain_rain_go_away(state, cfg, rounding):
    ecfg = cfg["effects"]["Rain, Rain Go Away"]
    gain_h = set(ecfg["gain_habitats"])
    loss_h = set(ecfg["loss_habitats"])
    for sp in state.values():
        habitats = set(sp["habitat"])
        if habitats & loss_h:
            modify_population(sp, ecfg["loss_multiplier"], rounding)
        elif habitats & gain_h:
            modify_population(sp, ecfg["gain_multiplier"], rounding)


def event_tree_finches_unite(state, cfg, rounding):
    ecfg = cfg["effects"]["Tree Finches Unite"]
    src = ecfg["source_species"]
    dst = ecfg["target_species"]
    if src not in state or dst not in state:
        return
    transfer = apply_rounding(state[src]["population"] * ecfg["transfer_fraction"], rounding)
    state[src]["population"] -= transfer
    state[dst]["population"] += transfer


def event_veggies_split(state, cfg, rounding):
    ecfg = cfg["effects"]["Veggies Split"]
    src = ecfg["source_species"]
    new_name = ecfg["new_species_name"]
    if src not in state:
        return
    transfer = apply_rounding(state[src]["population"] * ecfg["transfer_fraction"], rounding)
    state[src]["population"] -= transfer
    if new_name not in state:
        new_sp = copy.deepcopy(state[src])
        new_sp["name"] = new_name
        overrides = ecfg.get("new_species_overrides", {})
        for key, val in overrides.items():
            new_sp[key] = copy.deepcopy(val)
        new_sp["population"] = transfer
        new_sp["mutations"] = []
        new_sp["metadata"] = {}
        state[new_name] = new_sp
    else:
        state[new_name]["population"] += transfer


EVENT_HANDLERS = {
    "Everything is Fine": event_everything_is_fine,
    "Conservation": event_conservation,
    "Drought": event_drought,
    "Dry Weather": event_dry_weather,
    "Fewer Seeds": event_fewer_seeds,
    "Floods": event_floods,
    "Food is Scarce": event_food_is_scarce,
    "Helpful Mutation": event_helpful_mutation,
    "Incubation Time": event_incubation_time,
    "Insects Decline": event_insects_decline,
    "More Flowers": event_more_flowers,
    "Ocean Levels Rise": event_ocean_levels_rise,
    "Owls and Hawks Soar": event_owls_and_hawks_soar,
    "Parasitic Fly": event_parasitic_fly,
    "Predators Decline": event_predators_decline,
    "Rain, Rain Go Away": event_rain_rain_go_away,
    "Tree Finches Unite": event_tree_finches_unite,
    "Veggies Split": event_veggies_split,
}


# ---------------------------------------------------------------------------
# Simulation
# ---------------------------------------------------------------------------

def build_deck(event_counts: Dict[str, int]) -> List[str]:
    deck = []
    for event_name, count in event_counts.items():
        if count < 0:
            raise ValueError(f"Negative count for event {event_name}: {count}")
        deck.extend([event_name] * int(count))
    if not deck:
        raise ValueError("Deck is empty. Provide at least one event card.")
    return deck


def draw_event(deck: List[str], draw_mode: str, rng: random.Random) -> Tuple[str, List[str]]:
    if draw_mode == "replacement":
        return rng.choice(deck), deck
    if draw_mode == "deck":
        if not deck:
            raise ValueError("Tried to draw from an empty deck.")
        idx = rng.randrange(len(deck))
        event = deck[idx]
        next_deck = deck[:idx] + deck[idx + 1 :]
        return event, next_deck
    raise ValueError(f"Unknown draw_mode: {draw_mode}")


def snapshot_round(game_id: int, round_idx: int, event_name: str, state: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows = []
    for name, sp in state.items():
        rows.append({
            "game_id": game_id,
            "round": round_idx,
            "event": event_name,
            "species": name,
            "population": sp["population"],
            "num_mutations": len(sp.get("mutations", [])),
            "diet_breadth": len(set(sp["diet"])),
            "habitat_breadth": len(set(sp["habitat"])),
        })
    return rows


def summarize_game(game_id: int, state: Dict[str, Dict[str, Any]], first_extinction_round: Optional[int], rounds_played: int, event_history: List[str], extinction_threshold: float) -> Dict[str, Any]:
    populations = {name: sp["population"] for name, sp in state.items()}
    total_population = sum(populations.values())
    surviving = {name: pop for name, pop in populations.items() if pop > extinction_threshold}
    num_surviving = len(surviving)
    num_extinctions = len(populations) - num_surviving
    winner = None
    dominance_ratio = 0.0
    if populations:
        winner = max(populations, key=populations.get)
        if total_population > 0:
            dominance_ratio = populations[winner] / total_population
    return {
        "game_id": game_id,
        "winner": winner,
        "winner_population": populations.get(winner, 0) if winner else 0,
        "total_population": total_population,
        "surviving_species": num_surviving,
        "num_species": len(populations),
        "num_extinctions": num_extinctions,
        "first_extinction_round": first_extinction_round,
        "rounds_played": rounds_played,
        "dominance_ratio": dominance_ratio,
        "final_entropy": entropy_from_counts(populations.values()),
        "final_gini": gini_from_counts(populations.values()),
        "event_sequence": " | ".join(event_history),
        **{f"final_pop__{name}": pop for name, pop in sorted(populations.items())},
    }


def run_one_game(game_id: int, cfg: Dict[str, Any], rng: random.Random, keep_history: bool = True) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    rounds = int(cfg["rounds"])
    initial_population = cfg["initial_population"]
    rounding = cfg["rounding"]
    extinction_threshold = cfg.get("extinction_threshold", 0)

    state = make_species_state(cfg["species"], initial_population)
    deck = build_deck(cfg["event_counts"])
    draw_mode = cfg["draw_mode"]

    history_rows: List[Dict[str, Any]] = []
    event_history: List[str] = []
    first_extinction_round: Optional[int] = None

    for round_idx in range(1, rounds + 1):
        if draw_mode == "deck" and not deck:
            break

        event_name, deck = draw_event(deck, draw_mode, rng)
        handler = EVENT_HANDLERS[event_name]

        if event_name == "Helpful Mutation":
            handler(state, cfg, rounding, rng)
        else:
            handler(state, cfg, rounding)

        event_history.append(event_name)

        extinct_now = any(extinct(sp, extinction_threshold) for sp in state.values())
        if extinct_now and first_extinction_round is None:
            first_extinction_round = round_idx

        if keep_history:
            history_rows.extend(snapshot_round(game_id, round_idx, event_name, state))

    summary = summarize_game(
        game_id=game_id,
        state=state,
        first_extinction_round=first_extinction_round,
        rounds_played=len(event_history),
        event_history=event_history,
        extinction_threshold=extinction_threshold,
    )
    return summary, history_rows


def run_many_games(cfg: Dict[str, Any], n_games: int, seed: Optional[int], keep_history: bool = True) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    master_rng = random.Random(seed)
    summaries: List[Dict[str, Any]] = []
    history_rows: List[Dict[str, Any]] = []

    for game_id in range(1, n_games + 1):
        game_seed = master_rng.randrange(2**32)
        rng = random.Random(game_seed)
        summary, rows = run_one_game(game_id, cfg, rng, keep_history=keep_history)
        summary["game_seed"] = game_seed
        summaries.append(summary)
        if keep_history:
            history_rows.extend(rows)

    return summaries, history_rows


# ---------------------------------------------------------------------------
# Aggregate metrics
# ---------------------------------------------------------------------------

def compute_aggregate_metrics(summaries: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not summaries:
        return {}

    winners = Counter(s["winner"] for s in summaries if s["winner"] is not None)
    all_species = sorted({
        key.replace("final_pop__", "")
        for s in summaries
        for key in s.keys()
        if key.startswith("final_pop__")
    })

    extinction_counts = Counter()
    win_counts = Counter()
    avg_final_pop = {name: [] for name in all_species}
    dominance_ratios = []
    total_populations = []
    surviving_species = []
    first_extinction_rounds = []
    over_40pct = 0
    over_half_extinct = 0
    any_extinction = 0

    for s in summaries:
        win_counts[s["winner"]] += 1
        dominance_ratios.append(float(s["dominance_ratio"]))
        total_populations.append(float(s["total_population"]))
        surviving_species.append(int(s["surviving_species"]))

        if s["first_extinction_round"] is not None:
            first_extinction_rounds.append(int(s["first_extinction_round"]))
            any_extinction += 1

        if s["num_extinctions"] > 0:
            any_extinction += 0  # already counted above if threshold-based extinction happened during play
        if s["num_extinctions"] > 0:
            any_extinction_marker = 1
        else:
            any_extinction_marker = 0
        if any_extinction_marker:
            pass

        if s["num_extinctions"] >= math.ceil(s["num_species"] / 2):
            over_half_extinct += 1
        if s["dominance_ratio"] > 0.40:
            over_40pct += 1

        for name in all_species:
            pop = s.get(f"final_pop__{name}", 0)
            avg_final_pop[name].append(float(pop))
            if pop <= 0:
                extinction_counts[name] += 1

    num_games = len(summaries)
    num_games_with_extinction = sum(1 for s in summaries if s["num_extinctions"] > 0)

    out = {
        "num_games": num_games,
        "winner_counts": dict(sorted(winners.items())),
        "winner_rates": {k: v / num_games for k, v in sorted(winners.items())},
        "species_extinction_rates": {
            name: extinction_counts[name] / num_games for name in all_species
        },
        "species_mean_final_population": {
            name: statistics.fmean(vals) if vals else 0.0 for name, vals in avg_final_pop.items()
        },
        "mean_total_population": statistics.fmean(total_populations) if total_populations else 0.0,
        "mean_surviving_species": statistics.fmean(surviving_species) if surviving_species else 0.0,
        "fraction_games_with_any_extinction": num_games_with_extinction / num_games,
        "fraction_games_with_half_or_more_species_extinct": over_half_extinct / num_games,
        "fraction_games_with_dominant_species_over_40pct": over_40pct / num_games,
        "mean_dominance_ratio": statistics.fmean(dominance_ratios) if dominance_ratios else 0.0,
        "mean_first_extinction_round": (
            statistics.fmean(first_extinction_rounds) if first_extinction_rounds else None
        ),
    }
    return out


# ---------------------------------------------------------------------------
# I/O
# ---------------------------------------------------------------------------

def write_csv(rows: List[Dict[str, Any]], path: Path) -> None:
    fieldnames = sorted({k for row in rows for k in row.keys()})
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def load_config(config_path: Optional[Path]) -> Dict[str, Any]:
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if config_path is None:
        return cfg
    with config_path.open("r", encoding="utf-8") as f:
        user_cfg = json.load(f)
    cfg = deep_merge(cfg, user_cfg)
    return cfg


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Batch simulation and tuning engine for Darwin's Finches."
    )
    parser.add_argument("--config", type=Path, default=None, help="JSON config file.")
    parser.add_argument("--games", type=int, default=1000, help="Number of games to simulate.")
    parser.add_argument("--seed", type=int, default=12345, help="Master RNG seed.")
    parser.add_argument("--rounds", type=int, default=None, help="Override config rounds.")
    parser.add_argument("--initial-pop", type=float, default=None, help="Override config initial population.")
    parser.add_argument("--rounding", type=str, default=None, choices=["floor", "ceil", "nearest", "none"], help="Override config rounding.")
    parser.add_argument("--draw-mode", type=str, default=None, choices=["deck", "replacement"], help="Override config draw mode.")
    parser.add_argument("--summary-out", type=Path, default=Path("finch_summary.csv"), help="Per-game summary CSV.")
    parser.add_argument("--journal-out", type=Path, default=None, help="Per-round long-format journal CSV.")
    parser.add_argument("--metrics-out", type=Path, default=Path("finch_metrics.json"), help="Aggregate metrics JSON.")
    parser.add_argument("--no-history", action="store_true", help="Do not retain or write per-round history.")
    parser.add_argument("--write-default-config", type=Path, default=None, help="Write the default config JSON and exit.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    if args.write_default_config is not None:
        with args.write_default_config.open("w", encoding="utf-8") as f:
            json.dump(DEFAULT_CONFIG, f, indent=2)
        print(f"Wrote default config to {args.write_default_config}")
        return

    cfg = load_config(args.config)
    if args.rounds is not None:
        cfg["rounds"] = args.rounds
    if args.initial_pop is not None:
        cfg["initial_population"] = args.initial_pop
    if args.rounding is not None:
        cfg["rounding"] = args.rounding
    if args.draw_mode is not None:
        cfg["draw_mode"] = args.draw_mode

    keep_history = not args.no_history and args.journal_out is not None
    summaries, history_rows = run_many_games(
        cfg=cfg,
        n_games=args.games,
        seed=args.seed,
        keep_history=keep_history,
    )

    if args.summary_out is not None:
        write_csv(summaries, args.summary_out)
        print(f"Wrote per-game summary CSV to {args.summary_out}")

    if args.journal_out is not None and keep_history:
        write_csv(history_rows, args.journal_out)
        print(f"Wrote per-round journal CSV to {args.journal_out}")

    metrics = compute_aggregate_metrics(summaries)
    if args.metrics_out is not None:
        with args.metrics_out.open("w", encoding="utf-8") as f:
            json.dump(metrics, f, indent=2)
        print(f"Wrote aggregate metrics JSON to {args.metrics_out}")

    print("\nTop-line metrics:")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
