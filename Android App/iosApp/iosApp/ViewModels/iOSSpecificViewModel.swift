import Foundation
import shared

class iOSSpecificViewModel: ObservableObject {
    private let sharedViewModel: SharedViewModel
    
    @Published private(set) var exchanges: [Exchange] = []
    @Published private(set) var isLoading = false
    @Published private(set) var error: String?
    
    init(sharedViewModel: SharedViewModel) {
        self.sharedViewModel = sharedViewModel
        
        // Observe shared view model's state
        sharedViewModel.state.watch { [weak self] state in
            DispatchQueue.main.async {
                self?.isLoading = state.isLoading
                self?.error = state.error
                if let exchanges = state.exchanges {
                    self?.exchanges = exchanges
                }
            }
        }
    }
    
    func loadExchanges() {
        sharedViewModel.loadExchanges()
    }
} 