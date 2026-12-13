# Qiduo (Cloris) Chen | AAI6600 Applied AI | Final Group Project: Integrated AI Decision System | Search component | December 2026
"""
search.py
The search algorithms for the Search component (owner: Qiduo Chen).

These are adapted from my AAI6600 Assignment 2.11 maze solver
(maze_solvers.py). The structure of each algorithm is the same as in the
maze version: take a state out of the frontier, stop if it is the goal,
otherwise add its neighbours. The ONLY difference between the algorithms is
which state they take out first.

What changed from the maze version (see the "From assignment to system"
table in the README):

    Maze version                      This version
    -------------------------------   ----------------------------------------
    state = a cell (row, col)         state = a frozenset of facts that are
                                      true (e.g. ("deleted", "A004-vm-6"))
    get_neighbors(grid, cell)         problem.neighbors(state) gives
                                      (next_state, step, minutes)
    every move costs 1                every step costs its minutes
    goal = the cell marked E          goal = every goal fact is true
    h = Manhattan distance            h = problem.heuristic(state)
    returns the path of cells         returns the list of steps, so we can
                                      print the work plan
    BFS, DFS, A*                      BFS, UCS, A* (UCS added: it is the fair
                                      uninformed baseline when steps have
                                      different costs)

Each function returns a dictionary, as in the maze version:
    "path"         - list of steps from the start to the goal, or None
    "cost"         - total minutes of the path (None if no path)
    "explored"     - set of states the algorithm expanded
    "max_frontier" - largest size of the frontier
"""

import heapq
import itertools
from collections import deque


def build_path(came_from, goal):
    """Walk backwards from the goal to the start using `came_from`.

    In the maze, came_from[cell] was the previous cell. Here it also keeps
    the step that was taken, because the step is what we want to print.
    """
    steps = []
    state = goal
    while came_from[state] is not None:
        previous, step = came_from[state]
        steps.append(step)
        state = previous
    steps.reverse()
    return steps


def path_cost(steps):
    """Total minutes of a list of steps."""
    return sum(step.minutes for step in steps)


def result(path, explored, max_frontier):
    return {"path": path,
            "cost": None if path is None else path_cost(path),
            "explored": explored, "max_frontier": max_frontier}


def bfs(problem):
    """Breadth-First Search: a queue, so the OLDEST state is taken first.

    BFS finds the plan with the FEWEST steps, not the fewest minutes,
    because it ignores step costs. That is why UCS is added below.
    """
    start = problem.start
    frontier = deque([start])
    came_from = {start: None}          # also records which states were seen
    explored = set()
    max_frontier = 1

    while frontier:
        current = frontier.popleft()   # oldest state
        explored.add(current)
        if problem.is_goal(current):
            return result(build_path(came_from, current), explored, max_frontier)

        for neighbor, step, _minutes in problem.neighbors(current):
            if neighbor not in came_from:
                came_from[neighbor] = (current, step)
                frontier.append(neighbor)
        max_frontier = max(max_frontier, len(frontier))

    return result(None, explored, max_frontier)


def ucs(problem):
    """Uniform-Cost Search: A* with h = 0 for every state.

    It takes the state with the lowest cost so far (g) first, so it finds
    the cheapest plan, but it has no idea which direction the goal is in.
    """
    return a_star(problem, use_heuristic=False)


def a_star_simple_h(problem):
    """A* with the simpler heuristic h1 (one rate for every resource)."""
    return a_star(problem, heuristic=problem.heuristic_simple)


def a_star(problem, use_heuristic=True, heuristic=None):
    """A* Search: a priority queue, so the state with the LOWEST f is taken.

    f = g + h
        g = minutes spent from the start to this state
        h = problem.heuristic(state), an estimate of the minutes still needed

    The heuristic never overestimates (see the README for the proof), so A*
    finds a cheapest plan. If two states have the same f, the one with the
    smaller h (closer to the goal) is taken first, as in the maze version.
    A counter is added as a last tie-breaker, because states (frozensets)
    cannot be compared with "<" the way maze cells could.
    """
    if heuristic is None:
        heuristic = problem.heuristic

    def h(state):
        return heuristic(state) if use_heuristic else 0

    counter = itertools.count()
    start = problem.start
    start_h = h(start)
    frontier = [(start_h, start_h, next(counter), start)]   # (f, h, tie, state)
    came_from = {start: None}
    minutes = {start: 0}                                     # g value of each state
    explored = set()
    max_frontier = 1

    while frontier:
        _, _, _, current = heapq.heappop(frontier)   # lowest f
        if current in explored:
            continue                                 # old, outdated entry
        explored.add(current)
        if problem.is_goal(current):
            return result(build_path(came_from, current), explored, max_frontier)

        for neighbor, step, step_minutes in problem.neighbors(current):
            new_minutes = minutes[current] + step_minutes
            # Only keep this route if it is cheaper than any found before.
            if neighbor not in minutes or new_minutes < minutes[neighbor]:
                minutes[neighbor] = new_minutes
                came_from[neighbor] = (current, step)
                h_value = h(neighbor)
                heapq.heappush(frontier, (new_minutes + h_value, h_value,
                                          next(counter), neighbor))
        max_frontier = max(max_frontier, len(frontier))

    return result(None, explored, max_frontier)


ALGORITHMS = {"A*": a_star, "A*-h1": a_star_simple_h, "UCS": ucs, "BFS": bfs}
