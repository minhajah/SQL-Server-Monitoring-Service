"""Checkpoint inspection and generation validation; no activation or writes."""
from .state import Checkpoint, IncrementalError, read_checkpoint, propose_history_position, counter_epoch
