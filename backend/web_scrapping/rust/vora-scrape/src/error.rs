//! Structured errors that cross the subprocess boundary.

#[derive(Debug, Clone)]
pub struct OpError {
    pub kind: &'static str,
    pub message: String,
}

impl OpError {
    pub fn value(message: impl Into<String>) -> Self {
        Self { kind: "ValueError", message: message.into() }
    }

    pub fn type_error(message: impl Into<String>) -> Self {
        Self { kind: "TypeError", message: message.into() }
    }

    pub fn runtime(message: impl Into<String>) -> Self {
        Self { kind: "RuntimeError", message: message.into() }
    }

    pub fn os(message: impl Into<String>) -> Self {
        Self { kind: "OSError", message: message.into() }
    }

    pub fn overflow(message: impl Into<String>) -> Self {
        Self { kind: "OverflowError", message: message.into() }
    }
}

pub type OpResult<T> = Result<T, OpError>;
