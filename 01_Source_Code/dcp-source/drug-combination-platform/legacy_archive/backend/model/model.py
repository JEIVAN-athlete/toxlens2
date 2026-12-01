import torch
import torch.nn.functional as F
from torch_geometric.nn import GATConv, global_mean_pool


class ToxicityGNN(torch.nn.Module):

    def __init__(self, num_node_features):
        super(ToxicityGNN, self).__init__()

        # GNN layers
        self.conv1 = GATConv(num_node_features, 64, heads=4)
        self.conv2 = GATConv(64 * 4, 128, heads=4)

        # ✅ FIXED fingerprint layer (2048 → 64)
        self.fp_layer = torch.nn.Linear(2048, 64)

        # combined layers
        self.fc1 = torch.nn.Linear(128 * 4 + 64, 64)
        self.fc2 = torch.nn.Linear(64, 1)

        # dropout
        self.dropout = torch.nn.Dropout(p=0.3)

    def forward(self, data):

        x, edge_index, batch = data.x, data.edge_index, data.batch

        # number of graphs in batch
        num_graphs = batch.max().item() + 1

        # ✅ FIXED reshape (important)
        fp = data.fp.view(num_graphs, 2048)

        # GNN
        x = self.conv1(x, edge_index)
        x = F.elu(x)

        x = self.conv2(x, edge_index)
        x = F.elu(x)

        x = global_mean_pool(x, batch)

        # fingerprint
        fp = self.fp_layer(fp)

        # combine
        x = torch.cat([x, fp], dim=1)

        # dense
        x = self.fc1(x)
        x = F.relu(x)
        x = self.dropout(x)

        x = self.fc2(x)

        return x