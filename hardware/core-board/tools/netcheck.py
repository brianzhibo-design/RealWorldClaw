"""Parse a KiCad s-expression netlist and compare it with expected connections."""
import json
import sys

from sexp import find, find_all, parse


def load_netlist(path):
    """Return {(ref, pin): net_name} and {net_name: [(ref, pin)]}."""
    with open(path, encoding="utf-8") as f:
        root = parse(f.read())
    nets = find(root, "nets")
    pin_net = {}
    net_pins = {}
    for n in find_all(nets, "net"):
        name = find(n, "name")[1]
        members = []
        for node in find_all(n, "node"):
            ref = find(node, "ref")[1]
            pin = find(node, "pin")[1]
            members.append((ref, pin))
            pin_net[(ref, pin)] = name
        net_pins[name] = members
    comps = {}
    for c in find_all(find(root, "components"), "comp"):
        ref = find(c, "ref")[1]
        props = {}
        for p in find_all(c, "property"):
            v = find(p, "value")  # flags such as exclude_from_bom carry no value
            props[find(p, "name")[1]] = v[1] if v else ""
        val = find(c, "value")
        fp = find(c, "footprint")
        props["Value"] = val[1] if val else ""
        props["Footprint"] = fp[1] if fp else ""
        comps[ref] = props
    return pin_net, net_pins, comps


def short(net):
    """Strip hierarchical prefix: '/Port P1/DET' -> 'DET'."""
    return net.rsplit("/", 1)[-1] if net.startswith("/") else net


def check(expect, pin_net, net_pins, refmap=None):
    """expect: list of (ref, pin, net or None). Returns list of problems."""
    problems = []
    for ref, pin, net in expect:
        r = refmap.get(ref, ref) if refmap else ref
        actual = pin_net.get((r, pin))
        if net is None:
            if actual is not None and len(net_pins.get(actual, [])) > 1:
                problems.append("%s.%s expected unconnected, got %s" % (r, pin, actual))
            continue
        if actual is None:
            problems.append("%s.%s expected %s, pin missing from netlist" % (r, pin, net))
            continue
        if short(actual) != net and actual != net:
            problems.append("%s.%s expected %s, got %s" % (r, pin, net, actual))
    return problems


if __name__ == "__main__":
    pin_net, net_pins, _ = load_netlist(sys.argv[1])
    expect = json.load(open(sys.argv[2]))
    probs = check(expect, pin_net, net_pins)
    print("\n".join(probs) if probs else "all %d expectations met" % len(expect))
    for name, pins in sorted(net_pins.items()):
        print(name, pins)
