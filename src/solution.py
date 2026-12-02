import sys
import pynusmv

from pynusmv.fsm import BddFsm, State
from pynusmv.prop import Spec
from pynusmv.dd import BDD
from pynusmv_lower_interface.nusmv.parser import parser

SPEC_TYPES = {
    "LTLSPEC": parser.TOK_LTLSPEC,
    "CONTEXT": parser.CONTEXT,
    "IMPLIES": parser.IMPLIES,
    "IFF": parser.IFF,
    "OR": parser.OR,
    "XOR": parser.XOR,
    "XNOR": parser.XNOR,
    "AND": parser.AND,
    "NOT": parser.NOT,
    "ATOM": parser.ATOM,
    "NUMBER": parser.NUMBER,
    "DOT": parser.DOT,
    "NEXT": parser.OP_NEXT,
    "OP_GLOBAL": parser.OP_GLOBAL,
    "OP_FUTURE": parser.OP_FUTURE,
    "UNTIL": parser.UNTIL,
    "EQUAL": parser.EQUAL,
    "NOTEQUAL": parser.NOTEQUAL,
    "LT": parser.LT,
    "GT": parser.GT,
    "LE": parser.LE,
    "GE": parser.GE,
    "TRUE": parser.TRUEEXP,
    "FALSE": parser.FALSEEXP,
}

BASIC_TYPES = {
    parser.ATOM,
    parser.NUMBER,
    parser.TRUEEXP,
    parser.FALSEEXP,
    parser.DOT,
    parser.EQUAL,
    parser.NOTEQUAL,
    parser.LT,
    parser.GT,
    parser.LE,
    parser.GE,
}

BOOLEAN_OP = {
    parser.AND,
    parser.OR,
    parser.XOR,
    parser.XNOR,
    parser.IMPLIES,
    parser.IFF,
}


def spec_to_bdd(model: BddFsm, spec: Spec) -> BDD:
    """
    Given a formula `spec` with no temporal operators, returns a BDD equivalent to
    the formula, that is, a BDD that contains all the states of `model` that
    satisfy `spec`
    """

    bddspec = pynusmv.mc.eval_simple_expression(model, str(spec))
    return bddspec


def is_boolean_formula(spec: Spec) -> bool:
    """
    Given a formula `spec`, checks if the formula is a boolean combination of base
    formulas with no temporal operators.
    """

    if spec.type in BASIC_TYPES:
        return True
    if spec.type == SPEC_TYPES["NOT"]:
        return is_boolean_formula(spec.car)
    if spec.type in BOOLEAN_OP:
        return is_boolean_formula(spec.car) and is_boolean_formula(spec.cdr)
    return False


def parse_formula(spec: Spec) -> tuple[Spec, Spec]:
    """
    Visit the syntactic tree of the formula `spec` to check if it is a leads-to formula,
    that is wether the formula is of the form

                    G (f -> F g)

    where f and g are boolean combination of basic formulas.

    If `spec` is a leads-to formula, the result is a pair where the first element is the
    formula f and the second element is the formula g. If `spec` is not a leads-to
    formula, then the result is None.
    """

    # the root of a spec should be of type CONTEXT
    if spec.type != SPEC_TYPES["CONTEXT"]:
        return None
    # the right child of a context is the main formula
    spec = spec.cdr
    # the root of a leads-to formula should be of type OP_GLOBAL
    if spec.type != SPEC_TYPES["OP_GLOBAL"]:
        return None
    # The formula in the scope of the G operator must be of type IMPLIES
    spec = spec.car
    if spec.type != SPEC_TYPES["IMPLIES"]:
        return None
    # Check if lhs of the implication is a formula with no temporal operators
    f_formula = spec.car
    if not is_boolean_formula(f_formula):
        return None
    # Check if rhs of the implication is a F g formula
    g_formula = spec.cdr
    if g_formula.type != SPEC_TYPES["OP_FUTURE"]:
        return None
    g_formula = g_formula.car
    if not is_boolean_formula(g_formula):
        return None
    return (f_formula, g_formula)


def symbolic_reachability(model: BddFsm) -> list[BDD]:
    """
    Compute the region of all states reachable 
    from the initial states of the FSM, keeping tracks of the frontiers
    """

    reachable_states = []
    init = model.init.intersection(model.state_constraints)
    visited = init
    new = init

    if not init.is_false():
        reachable_states.append(init)
    
    while not new.is_false():
        new = model.post(new).diff(visited)
        visited = visited.union(new)
        if not new.is_false():
            reachable_states.append(new)
    return reachable_states


def infinite_true_execution(model: BddFsm, property: BDD) -> BDD:
    """
    Compute the region of all states from which there is 
    an infinite execution where the Boolean property (varphi) 
    holds in every state along the execution
    """

    forever_true = model.state_constraints
    
    while True:
        previous_states = model.pre(forever_true, property).intersection(forever_true)
        if previous_states.equal(forever_true):
            return forever_true
        forever_true = previous_states


def counterexample_prefix(fsm: BddFsm, reachable_states: list[BDD], bad_execution: BDD, frontier: int) -> tuple[list[dict], State]:
    """
    Reconstruct the shortest finite prefix trace from an initial state to a
    violating trigger state in `bad_execution` at index `frontier`.

    Returns a pair `(prefix, trigger_state)` where `prefix` is an alternating
    list of state and input dictionaries `[s_0, i_0, ..., s_k]` and
    `trigger_state` is the concrete `State` object corresponding to `s_k`.
    """

    trigger_state = fsm.pick_one_state(bad_execution)
    current_state = trigger_state
    prefix = [current_state.get_str_values()]

    for j in range(frontier - 1, -1, -1):
        predecessors = fsm.pre(current_state).intersection(reachable_states[j])
        previous_state = fsm.pick_one_state(predecessors)
        input = fsm.pick_one_inputs(fsm.get_inputs_between_states(previous_state, current_state))

        prefix.append(input.get_str_values())
        prefix.append(previous_state.get_str_values())

        current_state = previous_state

    prefix.reverse()
    return prefix, trigger_state
    

def counterexample_loop(fsm: BddFsm, trigger_state: State, trigger_transitions: BDD, negated_g: BDD, always_negated_g: BDD) -> list[dict]:
    """
    Extend an execution forward from `trigger_state` inside `always_negated_g`
    until a state repeats, forming the looping suffix of a counterexample.

    Enforces `trigger_transitions` (f and not g, over states and inputs) on the
    first transition out of `trigger_state` and `negated_g` thereafter, returning
    an alternating list of input and state
    dictionaries `[i_k, s_{k+1}, ..., s_m]` where `s_m` matches a previously
    visited state from `trigger_state` onward.
    """
    
    loop = []
    visited_states = [trigger_state]
    current_state = trigger_state
    constraints = trigger_transitions

    while True:
        next_state = fsm.pick_one_state(fsm.post(current_state, constraints).intersection(always_negated_g))
        input = fsm.pick_one_inputs(
            fsm.get_inputs_between_states(current_state, next_state)
               .intersection(constraints.intersection(current_state)))
        
        loop.append(input.get_str_values())
        loop.append(next_state.get_str_values())

        if any(next_state.equal(s) for s in visited_states):
            return loop

        visited_states.append(next_state)
        current_state = next_state
        constraints = negated_g


def check_leadsto_spec(spec: Spec) -> tuple[bool, tuple[dict, ...] | None] | None:
    """
    Returns wheter the loaded SMV model satisfies or not
    the leads-to formula `spec`, that is, whether all
    executions of the model satisfies `spec` or not.
    """

    parsed = parse_formula(spec)
    if parsed is None:
        return None

    fsm = pynusmv.glob.prop_database().master.bddFsm
    f = spec_to_bdd(fsm, parsed[0])
    negated_g = spec_to_bdd(fsm, parsed[1]).not_()

    always_negated_g = infinite_true_execution(fsm, negated_g)

    trigger_transitions = f.intersection(negated_g)
    bad_states = fsm.pre(always_negated_g, trigger_transitions)

    reachable_states = symbolic_reachability(fsm)

    for index, frontier in enumerate(reachable_states):
        bad_execution = frontier.intersection(bad_states)

        if not bad_execution.is_false():
            (prefix, trigger_state) = counterexample_prefix(fsm, reachable_states, bad_execution, index)
            loop = counterexample_loop(fsm, trigger_state, trigger_transitions, negated_g, always_negated_g)
            return (False, tuple(prefix + loop))            
        
    return (True, None)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage:", sys.argv[0], "filename.smv")
        sys.exit(1)

    pynusmv.init.init_nusmv()
    filename = sys.argv[1]
    pynusmv.glob.load_from_file(filename)
    pynusmv.glob.compute_model()
    type_ltl = pynusmv.prop.propTypes["LTL"]
    for index, prop in enumerate(pynusmv.glob.prop_database()):
        spec = prop.expr
        print(f"{index + 1}: {spec}")
        if prop.type != type_ltl:
            print("property is not LTLSPEC, skipping\n\n")
            continue
        res = check_leadsto_spec(spec)
        if res is None:
            print('Property is not a leads-to formula, skipping\n\n')
        elif res[0] == True:
            print("Property is respected\n\n")
        elif res[0] == False:
            print("Property is not respected\n")
            print("Counterexample:", res[1], "\n\n")

    pynusmv.init.deinit_nusmv()