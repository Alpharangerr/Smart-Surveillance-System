import os
import sys
import math
import random
import numpy as np
import torch
import torch.nn as nn
import torch.optim as optim

class ActionClassifierNet(nn.Module):
    def __init__(self, input_dim=16, hidden_dim=32, num_classes=3):
        super().__init__()
        self.gru = nn.GRU(input_dim, hidden_dim, batch_first=True, num_layers=1)
        self.fc = nn.Linear(hidden_dim, num_classes)
        
    def forward(self, x):
        out, _ = self.gru(x)
        return self.fc(out[:, -1, :])

def generate_synthetic_data(num_samples_per_class=600, seq_len=100):
    X = []
    y = []
    
    # Base standing pose
    # joints order: 0: s_l, 1: s_r, 2: e_l, 3: e_r, 4: w_l, 5: w_r, 6: h_l, 7: h_r
    base_pose = np.array([
        [-0.5, 1.0], [0.5, 1.0],   # shoulders
        [-0.7, 0.6], [0.7, 0.6],   # elbows
        [-0.7, 0.2], [0.7, 0.2],   # wrists
        [-0.3, 0.0], [0.3, 0.0]    # hips
    ])
    
    for _ in range(num_samples_per_class):
        # 1. Calm / Static Class (y = 0)
        seq = []
        for _ in range(seq_len):
            frame = base_pose + np.random.normal(0, 0.01, base_pose.shape)
            seq.append(frame.flatten())
        X.append(seq)
        y.append(0)
        
        # 2. Gesturing / Slow Movement Class (y = 1)
        seq = []
        gesturing_arm = random.choice(["left", "right", "both"])
        # Generate slow hand movement (raising hand slowly over seq_len frames)
        for t in range(seq_len):
            frame = base_pose.copy()
            angle = math.sin((t / seq_len) * 2.0 * math.pi) # multiple cycles over 100 frames
            if gesturing_arm in ("left", "both"):
                frame[2] = [-0.8, 0.6 + 0.3 * abs(angle)] # elbow
                frame[4] = [-0.8, 0.2 + 0.8 * abs(angle)] # wrist
            if gesturing_arm in ("right", "both"):
                frame[3] = [0.8, 0.6 + 0.3 * abs(angle)]
                frame[5] = [0.8, 0.2 + 0.8 * abs(angle)]
            frame += np.random.normal(0, 0.01, frame.shape)
            seq.append(frame.flatten())
        X.append(seq)
        y.append(1)
        
        # 3. Hitting / Punching Class (y = 2)
        seq = []
        num_punches = random.randint(1, 3)
        punch_intervals = []
        curr_start = random.randint(5, 15)
        for _ in range(num_punches):
            dur = random.randint(8, 15)
            if curr_start + dur < seq_len - 5:
                punch_intervals.append((curr_start, dur, random.choice(["left", "right"])))
                curr_start += dur + random.randint(8, 20)
                
        for t in range(seq_len):
            frame = base_pose.copy()
            for start, dur, arm in punch_intervals:
                if start <= t < (start + dur):
                    phase = (t - start) / dur
                    extension = math.sin(phase * math.pi)
                    if arm == "left":
                        frame[2] = [-0.9, 0.8]
                        frame[4] = [-0.7 - 1.2 * extension, 0.7 + 0.3 * extension]
                    else:
                        frame[3] = [0.9, 0.8]
                        frame[5] = [0.7 + 1.2 * extension, 0.7 + 0.3 * extension]
            frame += np.random.normal(0, 0.01, frame.shape)
            seq.append(frame.flatten())
        X.append(seq)
        y.append(2)
        
    return torch.tensor(X, dtype=torch.float32), torch.tensor(y, dtype=torch.long)

def train():
    print("Generating synthetic pose training dataset...")
    X_train, y_train = generate_synthetic_data()
    
    model = ActionClassifierNet()
    criterion = nn.CrossEntropyLoss()
    optimizer = optim.Adam(model.parameters(), lr=0.002)
    
    print("Training Action Classifier GRU model...")
    model.train()
    for epoch in range(100):
        optimizer.zero_grad()
        outputs = model(X_train)
        loss = criterion(outputs, y_train)
        loss.backward()
        optimizer.step()
        if (epoch + 1) % 10 == 0:
            print(f"  Epoch [{epoch+1}/100], Loss: {loss.item():.4f}")
            
    # Save the trained model
    model_path = os.path.join("c:/Users/adars/OneDrive/Desktop/FY Project/TestTwo/detector", "action_classifier.pth")
    torch.save(model.state_dict(), model_path)
    print(f"Model saved successfully to: {model_path}")

if __name__ == "__main__":
    train()
