"""Small CPU models. Forward returns independent thumb and ring logits."""
import torch
from torch import nn
from torch.nn import functional as F

from .features import CHANNELS


class CausalBlock(nn.Module):
    def __init__(self, dilation):
        super().__init__()
        self.left = 2 * dilation
        self.conv = nn.Conv1d(32, 32, 3, dilation=dilation)

    def forward(self, x):
        return x + F.relu(self.conv(F.pad(x, (self.left, 0))))


class TapNet(nn.Module):
    def __init__(self):
        super().__init__()
        self.layers = nn.Sequential(
            nn.Conv1d(CHANNELS, 32, 1),
            *(CausalBlock(d) for d in (1, 2, 4, 8)),
            nn.Conv1d(32, 2, 1),
        )

    def forward(self, x):
        return self.layers(x)[:, :, -1]


class LinearBaseline(nn.Module):
    """Logistic regression on last position, range and return from peak."""
    def __init__(self):
        super().__init__()
        self.head = nn.Linear(CHANNELS * 3, 2)

    def forward(self, x):
        last = x[:, :, -1]
        peak = x.amax(dim=2)
        return self.head(torch.cat((last, peak - x.amin(dim=2), peak - last), dim=1))


MODELS = {"cnn": TapNet, "linear": LinearBaseline}


def loss(logits, targets, weights):
    # Masked positions must contribute neither a target nor a gradient.
    safe = torch.where(weights > 0, targets, 0.)
    bce = F.binary_cross_entropy_with_logits(logits, safe, reduction="none")
    return (bce * weights).sum() / weights.sum().clamp_min(1e-8)
