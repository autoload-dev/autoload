.text
.tagtype __cpp_exception i32
.globl test_throw
.type test_throw,@function
test_throw:
  .functype test_throw (i32) -> ()
  local.get 0
  throw __cpp_exception
  end_function
