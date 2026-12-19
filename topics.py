# Adapted from ClipsAI clip/texttiler.py 8e73c8a. See ClipsAI-LICENSE.txt.
import numpy as np

def boundaries(gap_scores):
        num_gaps = len(gap_scores)
        depth_scores = np.zeros(num_gaps)
        for gap in range(num_gaps):
            gap_score = gap_scores[gap]
            # find left peak by iterating backward through gap scores
            left_peak = gap_score
            for i in range(gap, -1, -1):
                # move left until the gap score no longer increases
                if gap_scores[i] >= left_peak:
                    left_peak = gap_scores[i]
                else:
                    break

            # find right peak by iterating forward through gap scores
            right_peak = gap_score
            for i in range(gap, len(gap_scores), 1):
                # move right until the gap score no longer increases
                if gap_scores[i] >= right_peak:
                    right_peak = gap_scores[i]
                else:
                    break

            # calculate depth score
            depth_score = (left_peak - gap_score) + (right_peak - gap_score)
            depth_scores[gap] = depth_score

        N = num_gaps + 1
        boundaries = np.zeros(N)
        cutoff = depth_scores.mean() + depth_scores.std()
        BOUNDARY = 1
        # determine boundaries
        for i in range(len(depth_scores)):
            is_boundary = True
            # depth score must exceed cutoff
            if depth_scores[i] <= cutoff:
                is_boundary = False
            # depth score must exceed depth score of both neighbors
            left_neighbor = depth_scores[max(0, i - 1)]
            right_neighbor = depth_scores[min(i + 1, len(depth_scores) - 1)]
            if depth_scores[i] < left_neighbor:
                is_boundary = False
            if depth_scores[i] < right_neighbor:
                is_boundary = False
            if depth_scores[i] == left_neighbor and depth_scores[i] == right_neighbor:
                is_boundary = False

            # mark boundary
            if is_boundary is True:
                boundaries[i] = 1
            else:
                boundaries[i] = 0

        # last embedding is always a boundary
        boundaries[N - 1] = BOUNDARY

        return boundaries
