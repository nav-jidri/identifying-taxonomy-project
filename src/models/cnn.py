"""1D CNN taxonomic classifier."""

import torch
from torch import nn


def _block(c_in: int, c_out: int, k: int, pool: bool) -> list[nn.Module]:
    layers: list[nn.Module] = [nn.Conv1d(c_in, c_out, k, padding=k // 2), nn.BatchNorm1d(c_out), nn.ReLU()]
    return layers + [nn.MaxPool1d(2)] if pool else layers


class CNN(nn.Module):
    def __init__(self, n_species: int):
        super().__init__()
        self.features = nn.Sequential(*_block(4, 64, 7, True), *_block(64, 128, 5, True), *_block(128, 256, 3, False))
        self.drop = nn.Dropout(0.3)
        self.fc = nn.Linear(256, n_species)

    def embed(self, x: torch.Tensor) -> torch.Tensor:
        """(batch, 4, length) -> (batch, 256) global-average-pooled embedding."""
        return self.features(x).mean(dim=2)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.fc(self.drop(self.embed(x)))
