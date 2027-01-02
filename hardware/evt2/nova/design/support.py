"""Shared, pinned passives. Pins 1 through n follow the corresponding manufacturer land pattern."""

G, V = "GND", "+3V3"
SCL, SDA = "I2C_SCL", "I2C_SDA"


def basic(add):
    def cap(ref, x, y, a, b=G, kind="100n", rot=0):
        fp, val, mpn, c = {
            "100n": ("C0603", "100nF 50V X7R", "CC0603KRX7R9BB104", "C14663"),
            "1u": ("C0603", "1uF 50V X5R", "CL10A105KB8NNNC", "C15849"),
            "10u": ("C0805", "10uF 25V X5R", "CL21A106KAYNNNE", "C15850"),
            "22u": ("C0805", "22uF 25V X5R", "CL21A226MAQNNNE", "C45783"),
            "15p": ("C0603", "15pF C0G", "0603CG150J500NT", ""),
            "18p": ("C0603", "18pF C0G", "0603CG180J500NT", ""),
            "4.7u": ("C0805", "4.7uF 25V", "CL21A475KAQNNNE", ""),
        }[kind]
        add("C" + str(ref), val, fp, x, y, rot, [a, b], mpn=mpn, lcsc=c)

    def res(ref, x, y, a, b=V, ohms="10k", rot=0, dnp=False):
        token = {
            "10k": "1002",
            "5k1": "5101",
            "2k2": "2201",
            "1k": "1001",
            "22": "220J",
            "47k": "4702",
            "100k": "1003",
            "16k5": "1652",
            "16k9": "1692",
            "32k4": "3242",
            "34k8": "3482",
            "0": "0000",
            "33": "33R0",
        }[ohms]
        mpn = "0603WAF" + token + "T5E" if ohms != "0" else "0603WAF0000T5E"
        add(
            "R" + str(ref),
            ohms + " 1%" if ohms != "0" else "0R LINK",
            "R0603",
            x,
            y,
            rot,
            [a, b],
            mpn=mpn,
            lcsc={"10k": "C25804", "1k": "C21190", "0": "C21189"}.get(ohms, ""),
            dnp=dnp,
        )

    return cap, res
