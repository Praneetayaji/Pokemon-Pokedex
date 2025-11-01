from flask import Flask, render_template, request, redirect, url_for
import requests
from functools import lru_cache

app = Flask(__name__)
POKEAPI_BASE = "https://pokeapi.co/api/v2"
PAGE_SIZE = 20
REQUEST_TIMEOUT = 6  
# small cached fetch to reduce duplicate calls
@lru_cache(maxsize=512)
def fetch_json(url: str):
    resp = requests.get(url, timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()
    return resp.json()


def get_types():
    """Return list of type names (cached via fetch_json)."""
    url = f"{POKEAPI_BASE}/type"
    data = fetch_json(url)
    return [t['name'] for t in data.get('results', [])]


def get_pokemon_card_info_from_url(url: str):
    """Given a pokemon detail url, return minimal info for cards."""
    j = fetch_json(url)
    # Try official artwork first, fall back to front_default.
    artwork = j.get('sprites', {}).get('other', {}) \
              .get('official-artwork', {}).get('front_default') \
              or j.get('sprites', {}).get('front_default')
    return {
        "name": j.get('name'),
        "id": j.get('id'),
        "image": artwork,
        "types": [t['type']['name'] for t in j.get('types', [])],
    }


@app.route("/")
def index():
    page = max(int(request.args.get('page', 0)), 0)
    offset = page * PAGE_SIZE
    try:
        pokes_list_json = fetch_json(f"{POKEAPI_BASE}/pokemon?offset={offset}&limit={PAGE_SIZE}")
        results = pokes_list_json.get('results', [])
        # convert results (each has name & url) to card info by fetching each detail
        pokemons = []
        for r in results:
            try:
                info = get_pokemon_card_info_from_url(r['url'])
                pokemons.append(info)
            except Exception:
                # on failure, include name only
                pokemons.append({"name": r['name'], "image": None, "types": []})
        types = get_types()
        return render_template("index.html", pokemons=pokemons, page=page, types=types, selected_type=None)
    except Exception as e:
        return render_template("error.html", message=str(e))


@app.route("/type/<type_name>")
def filter_by_type(type_name):
    page = max(int(request.args.get('page', 0)), 0)
    offset = page * PAGE_SIZE
    try:
        type_json = fetch_json(f"{POKEAPI_BASE}/type/{type_name}")
        all_pokemon_entries = [p['pokemon'] for p in type_json.get('pokemon', [])]  # each: {"name","url"}
        # slice for pagination
        slice_entries = all_pokemon_entries[offset: offset + PAGE_SIZE]
        pokemons = []
        for e in slice_entries:
            try:
                info = get_pokemon_card_info_from_url(e['url'])
                pokemons.append(info)
            except Exception:
                pokemons.append({"name": e['name'], "image": None, "types": [type_name]})
        types = get_types()
        return render_template("index.html", pokemons=pokemons, page=page, types=types, selected_type=type_name, total=len(all_pokemon_entries))
    except Exception as e:
        return render_template("error.html", message=str(e))


@app.route("/search")
def search():
    q = request.args.get('q', '').strip().lower()
    if not q:
        return redirect(url_for('index'))
    try:
        pokemon = fetch_json(f"{POKEAPI_BASE}/pokemon/{q}")
        return redirect(url_for('pokemon_detail', name=pokemon['name']))
    except requests.HTTPError:
        return render_template("error.html", message=f"Pokémon '{q}' not found.")


def parse_evolution_chain(chain_json):
    """Return flattened list of species names from evolution chain."""
    names = []

    def walk(node):
        species = node.get('species', {}).get('name')
        if species:
            names.append(species)
        for evo in node.get('evolves_to', []):
            walk(evo)

    walk(chain_json.get('chain', {}))
    return names


@app.route("/pokemon/<name>")
def pokemon_detail(name):
    try:
        pokemon = fetch_json(f"{POKEAPI_BASE}/pokemon/{name}")
        # species -> evolution chain
        species = fetch_json(f"{POKEAPI_BASE}/pokemon-species/{name}")
        evo_chain_url = species.get('evolution_chain', {}).get('url')
        evolutions = []
        if evo_chain_url:
            evo_json = fetch_json(evo_chain_url)
            evo_names = parse_evolution_chain(evo_json)
            # for each evo name, fetch its image
            for en in evo_names:
                try:
                    pe = fetch_json(f"{POKEAPI_BASE}/pokemon/{en}")
                    artwork = pe.get('sprites', {}).get('other', {}).get('official-artwork', {}).get('front_default') \
                              or pe.get('sprites', {}).get('front_default')
                    evolutions.append({"name": en, "image": artwork})
                except Exception:
                    evolutions.append({"name": en, "image": None})
        # prepare moves short list to avoid huge output
        moves = [m['move']['name'] for m in pokemon.get('moves', [])][:12]
        stats = [{ "name": s['stat']['name'], "value": s['base_stat'] } for s in pokemon.get('stats', [])]
        types = [t['type']['name'] for t in pokemon.get('types', [])]
        # artwork to show on detail
        artwork = pokemon.get('sprites', {}).get('other', {}).get('official-artwork', {}).get('front_default') \
                  or pokemon.get('sprites', {}).get('front_default')
        return render_template("detail.html", pokemon={
            "name": pokemon.get('name'),
            "id": pokemon.get('id'),
            "image": artwork,
            "types": types,
            "abilities": [a['ability']['name'] for a in pokemon.get('abilities', [])],
            "moves": moves,
            "stats": stats
        }, evolutions=evolutions)
    except Exception as e:
        return render_template("error.html", message=str(e))


if __name__ == "__main__":
    app.run(debug=True)
