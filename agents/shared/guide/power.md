# Steam power

- Offshore pump 1200 water/s; boiler 1.8 MW; steam engine 0.9 MW.
  **1 pump : 20 boilers : 40 engines; each boiler feeds 2 engines.**
- Water goes into the boiler's short ends, steam leaves the middle of its long side, and an
  engine attaches by its short end.
- Boilers burn coal (or wood): feed them by inserter from a coal belt or chest. A dead boiler
  makes every electric machine show no_power at once: check boiler fuel first.
- **Fuel the boilers by belt before anything else** (critical check `power_fuel`). The usual
  build: electric (or burner) drills on a coal patch drop onto one belt; the belt runs along the
  row of boilers, one tile away; a burner inserter between belt and each boiler lifts coal in
  (it fuels itself from what it carries, so it keeps working when the power is out). The
  inserter faces the belt (its direction is the side it picks up from). One yellow belt lane of
  coal (7.5/s) feeds far more boilers than an early base has (a boiler burns 1.8 MW, about
  0.45 coal/s). Far coal patch? A long belt is still cheap: 100 belts is 150 iron plates.
- Check it worked: the boiler shows fuel rising with no body nearby, and `fac_progress`
  critical shows power_fuel passing. Then end the fuel keeper's duty.
- Small electric pole: wires reach 7.5 tiles, it powers a 5x5 area around itself. A machine must
  sit inside a pole's area; poles must chain back to the engines.
- Add engines before the factory needs them: assemblers and electric drills draw a lot; a
  brownout slows everything.
