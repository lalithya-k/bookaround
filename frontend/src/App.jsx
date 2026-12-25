import { useEffect, useState } from "react";
import "./App.css";

const DEMO_USER_ID = 5;

function App() {
  const [books, setBooks] = useState([]);
  const [search, setSearch] = useState("");

  const [selectedBook, setSelectedBook] = useState(null);
  const [copies, setCopies] = useState([]);

  const [loading, setLoading] = useState(true);
  const [copiesLoading, setCopiesLoading] = useState(false);
  const [requestingCopyId, setRequestingCopyId] = useState(null);

  const [error, setError] = useState(null);
  const [successMessage, setSuccessMessage] = useState("");

  const fetchBooks = async (searchTerm = "") => {
    try {
      setLoading(true);
      setError(null);

      const url = searchTerm
        ? `http://localhost:8000/books?search=${encodeURIComponent(searchTerm)}`
        : "http://localhost:8000/books";

      const response = await fetch(url);

      if (!response.ok) {
        throw new Error("Failed to load books");
      }

      const data = await response.json();
      setBooks(data);
    } catch (error) {
      setError(error.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchBooks();
  }, []);

  const handleSearch = (event) => {
    event.preventDefault();
    fetchBooks(search.trim());
  };

  const viewCopies = async (book) => {
    try {
      setSelectedBook(book);
      setCopies([]);
      setCopiesLoading(true);
      setError(null);
      setSuccessMessage("");

      const response = await fetch(
        `http://localhost:8000/books/${book.book_id}/copies?borrower_user_id=${DEMO_USER_ID}`
      );

      if (!response.ok) {
        const errorData = await response.json();

        throw new Error(
          errorData.detail || "Failed to load available copies"
        );
      }

      const data = await response.json();
      setCopies(data);
    } catch (error) {
      setError(error.message);
    } finally {
      setCopiesLoading(false);
    }
  };

  const requestBorrow = async (copyId) => {
    try {
      setRequestingCopyId(copyId);
      setError(null);
      setSuccessMessage("");

      const response = await fetch(
        "http://localhost:8000/borrows",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            copy_id: copyId,
            borrower_user_id: DEMO_USER_ID,
          }),
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          data.detail || "Failed to send borrow request"
        );
      }

      setSuccessMessage(
        `Borrow request #${data.loan_id} sent successfully!`
      );
    } catch (error) {
      setError(error.message);
    } finally {
      setRequestingCopyId(null);
    }
  };

  const goBackToBooks = () => {
    setSelectedBook(null);
    setCopies([]);
    setError(null);
    setSuccessMessage("");
  };

  if (selectedBook) {
    return (
      <div className="app">
        <button
          className="back-button"
          onClick={goBackToBooks}
        >
          ← Back to books
        </button>

        <header>
          <h1>{selectedBook.title}</h1>
          <p>{selectedBook.author || "Unknown author"}</p>
        </header>

        <main>
          <h2>Available copies</h2>

          {successMessage && (
            <p className="success-message">
              {successMessage}
            </p>
          )}

          {copiesLoading && <p>Loading copies...</p>}

          {error && (
            <p className="error-message">{error}</p>
          )}

          {!copiesLoading &&
            !error &&
            copies.length === 0 && (
              <p>No available copies nearby.</p>
            )}

          {!copiesLoading &&
            copies.length > 0 && (
              <div className="book-grid">
                {copies.map((copy) => (
                  <div
                    className="book-card"
                    key={copy.copy_id}
                  >
                    <h3>
                      {copy.condition.replaceAll("_", " ")}
                    </h3>

                    <p className="copy-fee">
                      ₹{copy.fee}
                    </p>

                    <p>{copy.distance_km} km away</p>

                    <p>
                      Borrow for {copy.lending_days} days
                    </p>

                    <button
                      onClick={() =>
                        requestBorrow(copy.copy_id)
                      }
                      disabled={
                        requestingCopyId === copy.copy_id
                      }
                    >
                      {requestingCopyId === copy.copy_id
                        ? "Sending..."
                        : "Request to borrow"}
                    </button>
                  </div>
                ))}
              </div>
            )}
        </main>
      </div>
    );
  }

  return (
    <div className="app">
      <header>
        <h1>📚 BookAround</h1>
        <p>Borrow books from readers around you.</p>
      </header>

      <main>
        <form
          className="search-bar"
          onSubmit={handleSearch}
        >
          <input
            type="text"
            placeholder="Search by title or author..."
            value={search}
            onChange={(event) =>
              setSearch(event.target.value)
            }
          />

          <button type="submit">
            Search
          </button>
        </form>

        <h2>Books</h2>

        {loading && <p>Loading books...</p>}

        {error && (
          <p className="error-message">{error}</p>
        )}

        {!loading &&
          !error &&
          books.length === 0 && (
            <p>No books found.</p>
          )}

        {!loading &&
          !error &&
          books.length > 0 && (
            <div className="book-grid">
              {books.map((book) => (
                <div
                  className="book-card"
                  key={book.book_id}
                >
                  <div className="book-placeholder">
                    📖
                  </div>

                  <h3>{book.title}</h3>

                  <p>
                    {book.author || "Unknown author"}
                  </p>

                  {book.edition && (
                    <p className="secondary">
                      {book.edition}
                    </p>
                  )}

                  <button
                    onClick={() => viewCopies(book)}
                  >
                    View copies
                  </button>
                </div>
              ))}
            </div>
          )}
      </main>
    </div>
  );
}

export default App;