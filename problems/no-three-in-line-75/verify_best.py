"""Standalone skeptic verifier | score=148.0 | receipt=72e64f5534563b6b"""
import json

BEST_SOLUTION = json.loads('{"points":[[25,0],[45,0],[44,1],[54,1],[22,2],[40,2],[15,3],[69,3],[3,4],[18,4],[30,5],[50,5],[36,6],[46,6],[40,7],[50,7],[19,8],[55,8],[11,9],[53,9],[37,10],[44,10],[32,11],[64,11],[21,12],[25,12],[14,13],[27,13],[51,14],[60,14],[42,15],[70,15],[16,16],[57,16],[39,17],[53,17],[8,18],[69,18],[1,19],[65,19],[9,20],[17,20],[45,21],[61,21],[14,22],[71,22],[5,23],[7,23],[26,24],[30,24],[61,25],[73,25],[34,26],[49,26],[6,27],[60,27],[0,28],[21,28],[1,29],[10,29],[49,30],[68,30],[15,31],[38,31],[35,32],[62,32],[2,33],[7,33],[17,34],[47,34],[31,35],[41,35],[10,36],[67,36],[6,37],[63,37],[32,38],[42,38],[26,39],[56,39],[66,40],[71,40],[11,41],[38,41],[35,42],[58,42],[5,43],[24,43],[63,44],[72,44],[52,45],[73,45],[13,46],[67,46],[24,47],[39,47],[0,48],[12,48],[43,49],[47,49],[66,50],[68,50],[2,51],[59,51],[12,52],[28,52],[56,53],[64,53],[8,54],[72,54],[4,55],[65,55],[20,56],[34,56],[16,57],[57,57],[3,58],[31,58],[13,59],[22,59],[46,60],[59,60],[48,61],[52,61],[9,62],[41,62],[29,63],[36,63],[20,64],[62,64],[18,65],[54,65],[23,66],[33,66],[27,67],[37,67],[23,68],[43,68],[55,69],[70,69],[4,70],[58,70],[33,71],[51,71],[19,72],[29,72],[28,73],[48,73]]}')

MAX_POINTS = 150
GRID_MAX = 74


def evaluate(solution: dict) -> float:
    points = solution["points"]
    if not isinstance(points, list) or not 1 <= len(points) <= MAX_POINTS:
        raise ValueError("Expected between 1 and 150 points")

    checked = []
    for point in points:
        if not isinstance(point, list) or len(point) != 2:
            raise ValueError("Every point must be an [x, y] pair")
        x, y = point
        if (
            isinstance(x, bool)
            or isinstance(y, bool)
            or not isinstance(x, int)
            or not isinstance(y, int)
        ):
            raise ValueError("Coordinates must be integers")
        if not 0 <= x <= GRID_MAX or not 0 <= y <= GRID_MAX:
            raise ValueError("Coordinates must lie in [0, 74]")
        checked.append((x, y))

    if len(set(checked)) != len(checked):
        raise ValueError("Points must be distinct")

    for i in range(len(checked) - 2):
        x1, y1 = checked[i]
        for j in range(i + 1, len(checked) - 1):
            x2, y2 = checked[j]
            dx = x2 - x1
            dy = y2 - y1
            for k in range(j + 1, len(checked)):
                x3, y3 = checked[k]
                if dx * (y3 - y1) - dy * (x3 - x1) == 0:
                    raise ValueError("Three points are collinear")

    return float(len(checked))

if __name__ == "__main__":
    s = evaluate(BEST_SOLUTION)
    print(f"VERIFIED_BEST_SCORE={s}")
